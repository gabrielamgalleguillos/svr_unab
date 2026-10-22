// Mostrar u ocultar la contraseña en la pantalla de ingreso
document.getElementById('ver-pwd').addEventListener('click', function () {
  const pwd = document.getElementById('pwd');
  const icono = document.getElementById('icono-ojo');
  if (pwd.type === 'password') {
    pwd.type = 'text';
    icono.classList.replace('fa-eye', 'fa-eye-slash');
  } else {
    pwd.type = 'password';
    icono.classList.replace('fa-eye-slash', 'fa-eye');
  }
});
