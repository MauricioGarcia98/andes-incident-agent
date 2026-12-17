"""Extrae los notebooks del Anexo E de la guía v2 a notebooks/NN_nombre.py.

Uso: python3 tools/extraer_notebooks.py
Busca encabezados '### Notebook `nombre`' seguidos de un bloque ```python ... ```.
"""
import re, pathlib

GUIA = pathlib.Path("docs/original/Proyecto_DE3_Agente_Incidentes_v2.md")
SALIDA = pathlib.Path("notebooks")

texto = GUIA.read_text(encoding="utf-8")
anexo = texto[texto.index("# PARTE E"):]
patron = re.compile(r"### Notebook `([^`]+)`.*?\n```[a-z]*\n(.*?)\n```", re.S)
SALIDA.mkdir(exist_ok=True)
for nombre, codigo in patron.findall(anexo):
    celdas = codigo.count("# COMMAND ----------") + 1
    (SALIDA / f"{nombre}.py").write_text(codigo + "\n", encoding="utf-8")
    print(f"{nombre:24s} {celdas:3d} celdas  {len(codigo.splitlines()):4d} líneas")
