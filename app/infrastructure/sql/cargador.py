"""Lee los archivos .sql de un perfil: SQL_DIR/<url del tipo>/<nombre>.sql."""

from __future__ import annotations

from pathlib import Path

from app.domain.tipos import TIPOS, TipoDocumento


class CargadorSql:
    def __init__(self, sql_dir: Path) -> None:
        self.sql_dir = Path(sql_dir)

    def tipos_activos(self) -> list[TipoDocumento]:
        if not self.sql_dir.is_dir():
            return []
        return [TIPOS[p.name] for p in sorted(self.sql_dir.iterdir()) if p.is_dir() and p.name in TIPOS]

    def ruta(self, tipo: TipoDocumento, nombre: str) -> Path:
        return self.sql_dir / tipo.url / f"{nombre}.sql"

    def sentencia(self, tipo: TipoDocumento, nombre: str) -> str | None:
        ruta = self.ruta(tipo, nombre)
        if not ruta.is_file():
            return None
        texto = ruta.read_text(encoding="utf-8").strip()
        while texto.endswith(";"):
            texto = texto[:-1].rstrip()
        return texto or None
