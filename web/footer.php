<style>
    /* Remove unwanted outline/border for mouse clicks */
    .btn-link:focus:not(:focus-visible) {
        outline: none;
        box-shadow: none;
        border: none;
    }
    
    /* Update footer link colors to match green theme */
    .footer .btn-link {
        color: var(--info-color) !important;
        text-decoration: none;
    }
    
    .footer .btn-link:hover {
        color: var(--primary-color) !important;
        text-decoration: underline;
    }
    
    .footer .btn-link i {
        color: var(--primary-color) !important;
    }
</style>

<!-- Footer Start -->
<div class="container-fluid bg-dark text-light footer pt-5 wow fadeIn" data-wow-delay="0.1s">
    <div class="container py-5">
        <div class="row g-5">
            <div class="col-lg-2 col-md-3 col-6 text-center">
                <a href="https://www.iari.res.in/" title='Visit IARI webpage' target='_blank' class=""><img class="responsive-img" src="images/iari.png" style="height:150px;width:158px;padding:10px;background-color:rgb(248, 248, 255);border-radius:0px" alt="ICAR-Indian Agricultural Research Institute logo"> </a>
            </div>
            <div class="col-lg-2 col-md-3 col-6 text-center">
                <a href="https://iasri.icar.gov.in/" title='Visit IASRI webpage' target='_blank' class=""><img class="responsive-img" src="images/iasri.png" style="height:150px;width:158px;padding:10px;background-color:rgb(248, 248, 255);border-radius:0px" alt="ICAR-Indian Agricultural Statistics Research Institute logo"> </a>
            </div>
            <div class="col-lg-5 col-md-6 col-12 d-flex flex-column justify-content-center text-center">
                <p class="mb-2"><a class="btn btn-link" href="others/ICAR_Data_Use_Licence.pdf" target="_blank"><i class="fas fa-book me-3"></i>ICAR Data Use Licence</a></p>
                <p class="mb-2"><a class="btn btn-link" href="contact.php"><i class="fas fa-envelope me-3"></i>Contact Us</a></p>
                <p class="mb-2"><a class="btn btn-link" href="https://github.com/asifalivk007/helicas" target="_blank"><i class="fa-brands fa-github me-3"></i>Source Code</a></p>
            </div>
<!-- Col : Visitor Globe -->
                <div class="col-lg-2 col-md-6 d-flex align-items-center justify-content-center flex-column p-0">
                  <div class="footer-map-section w-100 p-0">
                    <!-- Load 3D Engine Dependencies with explicit versions and UMD paths -->
                    <script src="https://unpkg.com/three@0.160.0/build/three.min.js"></script>
                    <script src="https://unpkg.com/globe.gl@2.32.2/dist/globe.gl.min.js"></script>
      
                    <!-- The visual placeholder frame for the footer -->
                    <div id="trafficGlobe" style="width: 100%; height: 180px; border-radius: 8px; overflow: hidden; background: transparent; margin: 0 auto; display: flex; justify-content: center; align-items: center; text-align: center;"></div>
                    <!-- Counter block directly under the globe -->
                    <div id="visitCounter" style="color: #ffffff; border: 1px solid #ffffff; border-radius: 12px; padding: 3px 10px; font-size: 11px; margin: 5px auto 0 auto; font-family: monospace, sans-serif; text-align: center; display: block; width: -moz-fit-content; width: fit-content;">Visitors: ... || Visits: ... </div>
      
                    <script>
                      // Ensure absolute path from the current directory
                      const dataUrl = '<?php echo rtrim(dirname($_SERVER["SCRIPT_NAME"]), "/\\\\"); ?>/globe-data.php';
                      
                      Promise.all([
                        fetch(dataUrl).then(async res => {
                          if (!res.ok) throw new Error(`HTTP ${res.status}: ${await res.text()}`);
                          return res.json();
                        }),
                        // Fetch GeoJSON for drawing the countries (landmass)
                        fetch('https://raw.githubusercontent.com/vasturiano/globe.gl/master/example/datasets/ne_110m_admin_0_countries.geojson')
                          .then(res => res.json())
                      ])
                      .then(([data, countries]) => {
                        if(data.error) {
                          throw new Error("API Error: " + data.error);
                        }
                        
                        if (typeof Globe === 'undefined') {
                          throw new Error("The globe.gl library failed to load (possibly blocked by an extension or network issue).");
                        }
                        
                        // Calculate and display total visits
                        
                        document.getElementById('visitCounter').innerHTML = `<strong>Visitors:</strong> ${(data.total_visitors || 0).toLocaleString()} <strong>||</strong> <strong>Visits:</strong> ${(data.total_visits || 0).toLocaleString()}`;
                        
                        const container = document.getElementById('trafficGlobe');
                        const gWidth = container.clientWidth || 200;
                        const gHeight = container.clientHeight || 180;
                        
                        const worldGlobe = Globe()
                          (container)
                          .width(gWidth)
                          .height(gHeight)
                          .backgroundColor('rgba(0,0,0,0)') 
                          .showGlobe(true)
                          .showAtmosphere(false)
                          // Draw landmass optimized (no heavy 3D walls)
                          .polygonsData(countries.features)
                          .polygonAltitude(0.01) 
                          .polygonCapColor(() => '#000f4d') 
                          .polygonSideColor(() => 'transparent') 
                          .polygonStrokeColor(() => '#666666') 
                          // Draw traffic data as flat dots
                          .labelsData(data.globe || [])
                          .labelLat(d => d.lat)
                          .labelLng(d => d.lng)
                          .labelDotRadius(1.5) 
                          .labelColor(() => '#fff700') 
                          .labelText(() => '') 
                          .labelAltitude(0.02) 
                          .labelLabel(d => `
                            <div style="background: rgba(10,10,10,0.9); padding: 4px 8px; border-radius: 4px; border: 1px solid #333; color: #fff; font-family: monospace, sans-serif; font-size: 8px;">
                              <strong></strong> ${d.label}<strong>:</strong> ${d.weight}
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
                              // When mouse leaves, wait exactly 2 seconds before resuming rotation
                              if (window.globeHoverTimeout) clearTimeout(window.globeHoverTimeout);
                              window.globeHoverTimeout = setTimeout(() => {
                                worldGlobe.controls().autoRotateSpeed = 3;
                              }, 2000);
                            }
                          });
                          
                        // Set faint color via globeMaterial for the base
                        const globeMat = worldGlobe.globeMaterial();
                        globeMat.color.set('#ffffff');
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
                        // Visitors must never see an analytics error in the footer: hide the
                        // globe quietly (e.g. before umami_config.php exists on a new server).
                        console.error('Globe Error:', err);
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

<style>
    /* Reduce size by 50% when screen width is below 600px */
    @media screen and (max-width: 1200px) {
        .responsive-img {
            height: 123px !important;
            /* % of the original height */
            width: 130px !important;
            /* % of the original width */
        }
    }

    @media screen and (max-width: 992px) {
        .responsive-img {
            height: 104px !important;
            /* % of the original height */
            width: 110px !important;
            /* % of the original width */
        }
    }

    @media screen and (max-width: 600px) {
        .responsive-img {
            height: 104px !important;
            /* % of the original height */
            width: 110px !important;
            /* % of the original width */
        }
    }

    @media screen and (max-width: 450px) {
        .responsive-img {
            height: 81px !important;
            /* % of the original height */
            width: 85px !important;
            /* % of the original width */
        }
    }
    @media screen and (max-width: 350px) {
        .responsive-img {
            height: 65px !important;
            /* % of the original height */
            width: 68px !important;
            /* % of the original width */
        }
    }
</style>


    <!-- Page Loader -->
    <script>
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
    <script src="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/js/bootstrap.bundle.min.js"></script>
    <!-- Chart.js -->
    <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
    <!-- jsPDF + AutoTable for client-side PDF export -->
    <script src="https://cdn.jsdelivr.net/npm/jspdf@2.5.1/dist/jspdf.umd.min.js"></script>
    <script src="https://cdn.jsdelivr.net/npm/jspdf-autotable@3.8.2/dist/jspdf.plugin.autotable.min.js"></script>
    <!-- API base URL: auto-detected from current host -->
    <?php
    $host = isset($_SERVER['HTTP_HOST']) ? $_SERVER['HTTP_HOST'] : 'localhost';
    $is_local = (strpos($host, 'localhost') !== false || strpos($host, '127.0.0.1') !== false);
    // Production: backend.php (PHP polling bridge) answers the FastAPI routes,
    // e.g. `${API_BASE}/api/status/<id>` -> backend.php?route=/api/status/<id>
    $api_base = $is_local ? 'http://localhost:8000' : 'backend.php?route=';
    ?>
    <script>window.CAS_API_BASE = '<?= htmlspecialchars($api_base) ?>';</script>
    <!-- Custom JavaScript -->
    <script src="js/script.js"></script>
</body>
</html>