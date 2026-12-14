"""Quick check of the environments of steps 2 and 3, without PSSMs:  python test_envs.py caspro|css"""
import sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
if sys.argv[1] == "caspro":
    sys.path.insert(0, str(HERE.parent / "caspro_cv"))
    import numpy as np, pandas, sklearn.metrics, torch
    from aatp import aatp, read_pssm
    from caspro_model import CombinedModel, make_loader, predict, set_seed, train_early_stopping
    from extract_esm import embed
    m = CombinedModel(); m.load_state_dict(torch.load(HERE / "inputs/best_combined_model.pth", map_location="cpu", weights_only=True))
    v = embed(["MKTAYIAKQRQISFVKSHFSRQ"], "mean_res", 0, torch.device("cpu"))
    assert v.shape == (1, 320); predict(m, v, np.zeros((1, 420), np.float32), torch.device("cpu"))
else:
    import warnings; warnings.filterwarnings("ignore")
    import joblib, lightgbm, numpy as np, pandas, sklearn
    from jax_unirep import get_reps
    sys.path.insert(0, str(HERE / "inputs/possum")); import featureGenerator
    assert (sklearn.__version__, lightgbm.__version__) == ("0.22.1", "3.2.1")
    M = {f: joblib.load(HERE / f"inputs/css_model/{f}.pkl") for f in ("LGBM", "GBDT", "RF", "ERT", "CRISPRCasStack")}
    q = np.hstack([M[f].predict_proba(np.zeros((1, 23))) for f in ("LGBM", "GBDT", "RF", "ERT")])
    assert M["CRISPRCasStack"].predict_proba(q).shape == (1, 2)
    assert np.asarray(get_reps("MKTAYIAKQRQISFVKSHFSRQ")[0][0]).shape == (1900,)
print(f"environment for {sys.argv[1]}: OK")
