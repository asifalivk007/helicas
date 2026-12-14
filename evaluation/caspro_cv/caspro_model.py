"""
caspro_model.py — CasPro-ESM2 model and training loop, transcribed from the official notebook
(ChaoruiYan019/CasPro-ESM2, model/CasPro-ESM2.ipynb).

Kept as in the notebook:
  - CombinedModel layer by layer; input x_320 has shape (B, 1, 320) (TensorDataset(x.unsqueeze(1), ...)).
  - set_seed: random / numpy / torch / cuda seeds + cudnn deterministic.
  - Adam lr 1e-3, CrossEntropyLoss, batch 32 shuffled, max 30 epochs, patience 5, delta 0.001.
  - Monitor loss = mean of per-batch losses over an unshuffled batch-32 loader.
  - EarlyStopping stores model.state_dict() without copying. Those tensors share storage with
    the live parameters, so the "best" model loaded at the stop is the current one: the final
    model is the stopping-epoch model (or the epoch-30 model). restore_best=True instead keeps a
    real copy and loads it at the end (sensitivity variant).
Changed: the monitor loader is an inner split of the outer-training fold, not the test set.
"""

import copy
import random

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.utils.data import DataLoader, TensorDataset

BATCH_SIZE = 32
LR = 0.001
MAX_EPOCHS = 30
PATIENCE = 5
DELTA = 0.001


def set_seed(seed=42):
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed(seed)
        torch.cuda.manual_seed_all(seed)
    torch.backends.cudnn.deterministic = True
    torch.backends.cudnn.benchmark = False


class CombinedModel(nn.Module):
    def __init__(self, conv_window_sizes=[9, 11, 13], aatp_input_size=420):
        super(CombinedModel, self).__init__()

        # Convolutional part for 320-dimensional features
        self.convs = nn.ModuleList([
            nn.Conv1d(in_channels=1, out_channels=4, kernel_size=w, padding=w//2) for w in conv_window_sizes
        ])
        self.pool = nn.MaxPool1d(kernel_size=2)
        conv_output_size = 4 * len(conv_window_sizes) * (320 // 2)

        # Fully connected layer to reduce the dimension of CNN output
        self.fc_reduce = nn.Linear(conv_output_size, 256)

        # Fully connected layers for AATP features
        self.fc_aatp1 = nn.Linear(aatp_input_size, 128)
        self.fc_aatp2 = nn.Linear(128, 64)

        # Final fully connected layers after concatenation
        self.fc1 = nn.Linear(256 + 64, 128)
        self.fc2 = nn.Linear(128, 2)

        self.relu = nn.ReLU()

    def forward(self, x_320, x_aatp):
        conv_outputs = []
        for conv in self.convs:
            conv_out = self.pool(self.relu(conv(x_320)))
            conv_outputs.append(conv_out.view(conv_out.size(0), -1))
        x_conv = torch.cat(conv_outputs, dim=1)
        x_conv = self.relu(self.fc_reduce(x_conv))

        x_aatp = self.relu(self.fc_aatp1(x_aatp))
        x_aatp = self.relu(self.fc_aatp2(x_aatp))

        x = torch.cat((x_conv, x_aatp), dim=1)
        x = self.relu(self.fc1(x))
        x = self.fc2(x)
        return x


class EarlyStopping:
    def __init__(self, patience=PATIENCE, delta=DELTA, copy_state=False):
        self.patience = patience
        self.delta = delta
        self.best_loss = None
        self.early_stop = False
        self.counter = 0
        self.best_model = None
        self.best_epoch = None
        self.copy_state = copy_state

    def __call__(self, val_loss, model, epoch):
        if self.best_loss is None or val_loss < self.best_loss - self.delta:
            self.best_loss = val_loss
            self.counter = 0
            # Official: a reference to the live state dict (aliasing). copy_state=True: a real copy.
            self.best_model = copy.deepcopy(model.state_dict()) if self.copy_state else model.state_dict()
            self.best_epoch = epoch
        else:
            self.counter += 1
            if self.counter >= self.patience:
                self.early_stop = True


def make_loader(x_esm, x_aatp, y, shuffle):
    """x_esm (N, 320), x_aatp (N, 420), y (N,) numpy arrays -> DataLoader as in the notebook."""
    ds = TensorDataset(torch.tensor(x_esm, dtype=torch.float32).unsqueeze(1),
                       torch.tensor(x_aatp, dtype=torch.float32),
                       torch.tensor(y, dtype=torch.long))
    return DataLoader(ds, batch_size=BATCH_SIZE, shuffle=shuffle)


def _epoch(model, loader, criterion, optimizer, device):
    model.train()
    running_loss = 0.0
    for x_320, x_aatp, labels in loader:
        x_320, x_aatp, labels = x_320.to(device), x_aatp.to(device), labels.to(device)
        optimizer.zero_grad()
        loss = criterion(model(x_320, x_aatp), labels.view(-1))
        loss.backward()
        optimizer.step()
        running_loss += loss.item()
    return running_loss / len(loader)


def _monitor_loss(model, loader, criterion, device):
    model.eval()
    val_loss = 0.0
    with torch.no_grad():
        for x_320, x_aatp, labels in loader:
            x_320, x_aatp, labels = x_320.to(device), x_aatp.to(device), labels.to(device)
            val_loss += criterion(model(x_320, x_aatp), labels.view(-1)).item()
    return val_loss / len(loader)


def train_early_stopping(model, train_loader, monitor_loader, device, restore_best=False,
                         epochs=MAX_EPOCHS, patience=PATIENCE):
    """Notebook's train_model_with_early_stopping. Returns (history, stop_epoch, best_epoch)."""
    criterion = nn.CrossEntropyLoss()
    optimizer = torch.optim.Adam(model.parameters(), lr=LR)
    early_stopping = EarlyStopping(patience=patience, delta=DELTA, copy_state=restore_best)
    history, stop_epoch = [], epochs
    for epoch in range(epochs):
        train_loss = _epoch(model, train_loader, criterion, optimizer, device)
        val_loss = _monitor_loss(model, monitor_loader, criterion, device)
        history.append((epoch + 1, train_loss, val_loss))
        early_stopping(val_loss, model, epoch + 1)
        if early_stopping.early_stop:
            stop_epoch = epoch + 1
            if not restore_best:
                model.load_state_dict(early_stopping.best_model)   # no-op, as in the notebook
            break
    if restore_best:
        model.load_state_dict(early_stopping.best_model)
    return history, stop_epoch, early_stopping.best_epoch


def train_fixed_epochs(model, train_loader, device, epochs):
    """Refit variant: train for a fixed number of epochs, no monitor."""
    criterion = nn.CrossEntropyLoss()
    optimizer = torch.optim.Adam(model.parameters(), lr=LR)
    return [(e + 1, _epoch(model, train_loader, criterion, optimizer, device), float("nan"))
            for e in range(epochs)]


def predict(model, x_esm, x_aatp, device):
    """Returns (prob of class 1, argmax prediction) as numpy arrays."""
    model.eval()
    with torch.no_grad():
        logits = model(torch.tensor(x_esm, dtype=torch.float32).unsqueeze(1).to(device),
                       torch.tensor(x_aatp, dtype=torch.float32).to(device))
        prob = F.softmax(logits, dim=1)[:, 1].cpu().numpy()
        _, pred = torch.max(logits.data, 1)
    return prob, pred.cpu().numpy()
