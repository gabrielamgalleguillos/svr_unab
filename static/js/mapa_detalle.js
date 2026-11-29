// Mapa de solo lectura con el domicilio y su geocerca (ficha de la persona)
(function () {
  const datos = JSON.parse(document.getElementById('datos-mapa').textContent);
  const punto = [datos.lat, datos.lon];
  const mapa = L.map('mapa').setView(punto, 17);
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    // OSM exige identificar el sitio de origen; solo se envía el dominio, nunca la ruta (con el enlace)
    referrerPolicy: 'strict-origin-when-cross-origin',
  }).addTo(mapa);
  L.marker(punto).addTo(mapa);
  L.circle(punto, { radius: datos.radio, color: '#4338ca', fillOpacity: 0.15 }).addTo(mapa);
})();
