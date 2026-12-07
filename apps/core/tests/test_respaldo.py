"""QA-05: resguardos del comando de restauración (la prueba real se hace con MariaDB)."""
import json

import pytest
from django.core.management import CommandError, call_command


@pytest.mark.parametrize("base", ["svr_db", "test_svr_db", "mysql"])
def test_nunca_restaura_sobre_una_base_protegida(base, tmp_path):
    with pytest.raises(CommandError, match="protegida"):
        call_command("restaurar_respaldo", str(tmp_path), "--base", base)


def test_rechaza_un_volcado_alterado(tmp_path):
    (tmp_path / "svr_db.sql").write_text("-- volcado alterado")
    (tmp_path / "manifiesto.json").write_text(json.dumps({
        "volcado": {"archivo": "svr_db.sql", "sha256": "0" * 64}, "filas": {}, "imagenes": {}}))
    with pytest.raises(CommandError, match="alterado"):
        call_command("restaurar_respaldo", str(tmp_path), "--base", "svr_restauracion")
