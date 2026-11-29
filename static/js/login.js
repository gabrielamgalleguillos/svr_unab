// Pantalla de ingreso: mostrar u ocultar la contraseña y recordar el correo en este equipo
(function () {
  const pwd = document.getElementById('pwd');
  const icono = document.getElementById('icono-ojo');
  const casillaVer = document.getElementById('mostrar-pwd');
  const casillaRecordar = document.getElementById('recordar-correo');
  const correo = document.querySelector('input[type="email"]');
  const CLAVE = 'svr_correo_recordado';

  function verContrasena(visible) {
    pwd.type = visible ? 'text' : 'password';
    icono.classList.toggle('fa-eye', !visible);
    icono.classList.toggle('fa-eye-slash', visible);
    casillaVer.checked = visible;
  }
  document.getElementById('ver-pwd').addEventListener('click', function () {
    verContrasena(pwd.type === 'password');
  });
  casillaVer.addEventListener('change', function () { verContrasena(casillaVer.checked); });

  // Solo se recuerda el correo, nunca la contraseña; la sesión dura lo mismo (una jornada)
  let guardado = null;
  try { guardado = localStorage.getItem(CLAVE); } catch (e) { /* almacenamiento bloqueado */ }
  if (guardado) {
    casillaRecordar.checked = true;
    if (!correo.value) { correo.value = guardado; pwd.focus(); }
  }
  document.getElementById('form-ingreso').addEventListener('submit', function () {
    try {
      if (casillaRecordar.checked) { localStorage.setItem(CLAVE, correo.value.trim()); }
      else { localStorage.removeItem(CLAVE); }
    } catch (e) { /* sin almacenamiento: no se recuerda */ }
  });
})();
