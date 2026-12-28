
<!-- Footer Start -->
<div class="container-fluid bg-dark text-light footer pt-5 wow fadeIn" data-wow-delay="0.1s">
    <div class="container py-5">
        <div class="row g-5 justify-content-center">
            <div class="col-lg-2 col-md-3 col-6 text-center">
                <a href="https://www.iari.res.in/" title='Visit IARI webpage' target='_blank' class=""><img class="responsive-img" src="images/iari.png" alt="ICAR-Indian Agricultural Research Institute logo"> </a>
            </div>
            <div class="col-lg-2 col-md-3 col-6 text-center">
                <a href="https://iasri.icar.gov.in/" title='Visit IASRI webpage' target='_blank' class=""><img class="responsive-img" src="images/iasri.png" alt="ICAR-Indian Agricultural Statistics Research Institute logo"> </a>
            </div>
            <div class="col-lg-5 col-md-6 col-12 d-flex flex-column justify-content-center text-center">
                <p class="mb-2"><a class="btn btn-link" href="others/ICAR_Data_Use_Licence.pdf" target="_blank"><i class="fas fa-book me-3"></i>ICAR Data Use Licence</a></p>
                <p class="mb-2"><a class="btn btn-link" href="contact.php"><i class="fas fa-envelope me-3"></i>Contact Us</a></p>
                <p class="mb-2"><a class="btn btn-link" href="https://github.com/asifalivk007/helicas" target="_blank"><i class="fa-brands fa-github me-3"></i>Source Code</a></p>
            </div>
<!-- Col : Visitor Globe -->
                <div id="footerGlobeCol" class="col-lg-2 col-md-6 d-flex align-items-center justify-content-center flex-column p-0">
                  <div class="footer-map-section w-100 p-0">
                    <!-- 3D engine, self-hosted so the footer does not depend on unpkg staying up.
                         globe.gl 2.32.2 (MIT) bundles its own three.js: do not also load three.min.js,
                         that loads a second copy of three and warns in the console. -->
                    <script src="js/vendor/globe.gl.min.js"></script>
                
                    <!-- The visual placeholder frame for the footer -->
                    <div id="trafficGlobe" style="width: 100%; height: 180px; border-radius: 8px; overflow: hidden; background: transparent; margin: 0 auto; display: flex; justify-content: center; align-items: center; text-align: center;"></div>
                    <!-- Counter block directly under the globe -->
                    <div id="visitCounter" style="color: #ffffff; border: 1px solid #ffffff; border-radius: 12px; padding: 3px 10px; font-size: 11px; margin: 5px auto 0 auto; font-family: monospace, sans-serif; text-align: center; display: block; width: -moz-fit-content; width: fit-content;">Visitors: ... || Visits: ... </div>
                
                    <script <?= $nonceAttr ?>>
                      // Ensure absolute path from the current directory
                      const dataUrl = '<?php echo rtrim(dirname($_SERVER["SCRIPT_NAME"]), "/\\"); ?>/globe-data.php';
                
                      Promise.all([
                        fetch(dataUrl).then(async res => {
                          if (!res.ok) throw new Error(`HTTP ${res.status}: ${await res.text()}`);
                          return res.json();
                        }),
                        // Fetch GeoJSON for drawing the countries (landmass)
                        // Country outlines (Natural Earth 110m, 177 features), self-hosted:
                        // raw.githubusercontent.com is blocked on many institutional networks,
                        // which used to leave the globe blank for exactly those visitors.
                        fetch('js/vendor/countries.geojson')
                          .then(res => res.json())
                      ])
                      .then(([data, countries]) => {
                        if(data.error) {
                          throw new Error("API Error: " + data.error);
                        }
                
                        if (typeof Globe === 'undefined') {
                          throw new Error("The globe.gl library failed to load (possibly blocked by an extension or network issue).");
                        }
                
                        document.getElementById('visitCounter').innerHTML = `<strong>Visitors:</strong> ${(Number(data.total_visitors) || 0).toLocaleString()} <strong>||</strong> <strong>Visits:</strong> ${(Number(data.total_visits) || 0).toLocaleString()}`;
                
                        const container = document.getElementById('trafficGlobe');
                        const gWidth = container.clientWidth || 200;
                        const gHeight = container.clientHeight || 180;
                
                        const worldGlobe = Globe()
                          (container)
                          .width(gWidth)
                          .height(gHeight)
                          .backgroundColor('#132a13')   // = --dark-color, the footer's own background
                          .showGlobe(true)
                          .showAtmosphere(false)
                          .polygonsData(countries.features)
                          .polygonAltitude(0.01)
                          .polygonCapColor(() => '#254e04')
                          .polygonSideColor(() => 'transparent')
                          .polygonStrokeColor(() => '#808080')
                          .labelsData(data.globe || [])
                          .labelLat(d => d.lat)
                          .labelLng(d => d.lng)
                          .labelDotRadius(1.5)
                          .labelColor(() => '#ffffff')
                          .labelText(() => '')
                          .labelAltitude(0.02)
                          .labelLabel(d => `
                            <div style="background: rgba(10,10,10,0.9); padding: 4px 8px; border-radius: 4px; border: 1px solid #333333; color: #ffffff; font-family: monospace, sans-serif; font-size: 8px;">
                              <strong></strong> ${escapeHtml(d.label)}<strong>:</strong> ${Number(d.weight) || 0}
                            </div>
                          `)
                          .onGlobeClick(() => window.open('https://analytics.example.org/share/CHANGE_ME', '_blank'))
                          .onPolygonClick(() => window.open('https://analytics.example.org/share/CHANGE_ME', '_blank'))
                          .onLabelClick(() => window.open('https://analytics.example.org/share/CHANGE_ME', '_blank'))
                          .onLabelHover(label => {
                            if (label) {
                              worldGlobe.controls().autoRotateSpeed = 0; // Instantly freeze when hovered
                              if (window.globeHoverTimeout) clearTimeout(window.globeHoverTimeout);
                            } else {
                              // When mouse leaves, wait before resuming rotation
                              if (window.globeHoverTimeout) clearTimeout(window.globeHoverTimeout);
                              window.globeHoverTimeout = setTimeout(() => {
                                worldGlobe.controls().autoRotateSpeed = 3;
                              }, 2000);
                            }
                          });
                
                        // Set faint color via globeMaterial for the base
                        const globeMat = worldGlobe.globeMaterial();
                        globeMat.color.set('#8f8f8f');
                        globeMat.transparent = true;
                        globeMat.opacity = 0.15;
                
                        // Apply flat lighting to remove shadows
                        const scene = worldGlobe.scene();
                        scene.children.forEach(c => {
                          if (c.type === 'AmbientLight') c.intensity = 6;
                          if (c.type === 'DirectionalLight') c.intensity = 0;
                        });
                
                        worldGlobe.controls().autoRotate = true;
                        worldGlobe.controls().autoRotateSpeed = 3;
                        worldGlobe.controls().enableZoom = false;
                        worldGlobe.controls().enablePan = false;
                        worldGlobe.pointOfView({ altitude: 1.7 });
                      })
                      .catch(err => {
                        // Visitors must never see an analytics error in the footer.
                        console.error('Globe Error:', err);
                        // .remove(), not style.display: the column carries Bootstrap's
                        // d-flex, which is display:flex !important and beats an inline style.
                        const colEl = document.getElementById('footerGlobeCol');
                        if (colEl) { colEl.remove(); return; }
                        const gEl = document.getElementById('trafficGlobe');
                        const cEl = document.getElementById('visitCounter');
                        if (gEl) gEl.style.display = 'none';
                        if (cEl) cEl.style.display = 'none';
                      });
                    </script>
                  </div>
                </div>
        </div>
    </div>
    <div class="container">
        <div class="copyright">
            <div class="row">
                <div class="col-md-6 text-center text-md-start mb-3 mb-md-0">
                    &copy; <?= date("Y") ?> HELI-Cas. All Rights Reserved
                </div>
                <div class="col-md-6 text-center text-md-end">
                    Designed and Developed by ICAR-IASRI, New Delhi
                </div>
            </div>
        </div>
    </div>
</div>
<!-- Footer End -->


    <!-- Page Loader -->
    <script <?= $nonceAttr ?>>
        const loaderStart = Date.now();
        window.addEventListener('load', function () {
            const loader = document.getElementById('page-loader');
            const elapsed = Date.now() - loaderStart;
            const minDisplay = 800;
            setTimeout(function () {
                loader.classList.add('hidden');
                setTimeout(() => loader.style.display = 'none', 400);
            }, Math.max(0, minDisplay - elapsed));
        });
    </script>

    <!-- Bootstrap JS -->
    <script src="js/vendor/bootstrap-5.3.0.bundle.min.js"></script>
    <!-- Chart.js -->
    <script src="js/vendor/chart-4.6.4.umd.min.js"></script>
    <!-- jsPDF + AutoTable for client-side PDF export -->
    <script src="js/vendor/jspdf-2.5.1.umd.min.js"></script>
    <script src="js/vendor/jspdf-autotable-3.8.2.min.js"></script>
    <!-- API base URL: auto-detected from current host -->
    <?php
    // $is_local is set in header.php
    // Production: backend.php (PHP polling bridge) answers the FastAPI routes,
    // e.g. `${API_BASE}/api/status/<id>` -> backend.php?route=/api/status/<id>
    $api_base = $is_local ? 'http://localhost:8000' : 'backend.php?route=';
    ?>
    <script <?= $nonceAttr ?>>window.CAS_API_BASE = '<?= htmlspecialchars($api_base) ?>';</script>
    <!-- Custom JavaScript -->
    <script src="js/script.js?v=<?= @filemtime(__DIR__ . '/js/script.js') ?: 1 ?>"></script>
</body>
</html>