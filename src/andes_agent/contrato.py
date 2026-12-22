"""Contrato de datos en YAML (Fase 21): una sola definición para el control del lote crudo y las
expectations del pipeline declarativo."""
import yaml


def cargar(ruta):
    with open(ruta, encoding="utf-8") as f:
        contrato = yaml.safe_load(f)
    validar_definicion(contrato)
    return contrato


def validar_definicion(contrato):
    """Falla temprano si el YAML está mal escrito (mejor un error al desplegar que un control que no controla)."""
    for clave in ("entidad", "clave", "campos"):
        if clave not in contrato:
            raise ValueError(f"al contrato le falta '{clave}'")
    for campo, regla in contrato["campos"].items():
        if not regla.get("tipos_json"):
            raise ValueError(f"el campo '{campo}' no tiene tipos_json")
    if contrato["clave"] not in contrato["campos"]:
        raise ValueError("la clave tiene que ser uno de los campos")
    return True


def verificar_esquema(tipos, contrato):
    """Compara los tipos que infirió Spark del JSON crudo ({campo: tipo}) con el contrato.
    Devuelve filas (check_name, status, metric, threshold, detail) para ops_dq_results."""
    filas = []
    for campo, regla in contrato["campos"].items():
        esperados = sorted(regla["tipos_json"])
        if campo not in tipos:
            ok = not regla.get("obligatorio", True)
            filas.append((f"contrato_{campo}", "PASS" if ok else "FAIL", 0.0 if ok else 1.0, 0.0,
                          f"Falta el campo {campo}" + (" (opcional)" if ok else "")))
            continue
        ok = tipos[campo] in regla["tipos_json"]
        filas.append((f"contrato_{campo}_tipo", "PASS" if ok else "FAIL", 0.0 if ok else 1.0, 0.0,
                      f"{campo} llegó como {tipos[campo]}; el contrato espera {esperados}"))
    extra = sorted(set(tipos) - set(contrato["campos"]))
    filas.append(("contrato_campos_extra", "PASS" if not extra else "FAIL", float(len(extra)), 0.0,
                  f"Campos que el contrato no conoce: {extra}" if extra else "Sin campos extra"))
    return filas


def reglas_de_valores(contrato):
    """Reglas sobre los VALORES, como expresiones SQL: {nombre: expresión que tiene que ser verdadera}.
    Las usan el control del lote (contando filas que no cumplen) y las expectations del pipeline."""
    reglas = {}
    for campo, regla in contrato["campos"].items():
        if regla.get("obligatorio", True):
            reglas[f"{campo}_no_nulo"] = f"{campo} IS NOT NULL"
        if "valores" in regla:
            lista = ", ".join(f"'{v}'" for v in regla["valores"])
            reglas[f"{campo}_valores"] = f"{campo} IN ({lista})"
        if "minimo" in regla:
            reglas[f"{campo}_minimo"] = f"{campo} >= {regla['minimo']}"
    return reglas
