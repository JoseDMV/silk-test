"""Valida el fragmento CloudFormation y los diagramas sin llamar a AWS."""

import json
import shutil
import subprocess
import xml.etree.ElementTree as XML
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
EVIDENCIAS = RAIZ / "documentacion" / "evidencias"


def encontrar_herramienta(nombre):
    ruta = shutil.which(nombre)
    alternativa = Path.home() / ".local" / "bin" / nombre
    if ruta:
        return ruta
    if alternativa.is_file():
        return str(alternativa)
    raise SystemExit(f"Falta instalar la herramienta: {nombre}")


def ejecutar(argumentos):
    return subprocess.run(argumentos, cwd=RAIZ, capture_output=True, text=True, check=False)


def verificar_arquitectura():
    EVIDENCIAS.mkdir(parents=True, exist_ok=True)
    lint = encontrar_herramienta("cfn-lint")
    guard = encontrar_herramienta("cfn-guard")
    resultado_lint = ejecutar(
        [lint, "-t", "ejercicio3/infraestructura.yaml", "-r", "us-east-2", "-f", "json"]
    )
    resultado_guard = ejecutar(
        [
            guard,
            "validate",
            "--rules",
            "ejercicio3/reglas.guard",
            "--data",
            "ejercicio3/infraestructura.yaml",
            "--output-format",
            "json",
            "--structured",
            "--show-summary",
            "none",
        ]
    )
    for nombre, resultado in [("cfn-lint", resultado_lint), ("cfn-guard", resultado_guard)]:
        (EVIDENCIAS / f"19-{nombre}.json").write_text(resultado.stdout)
        if resultado.returncode:
            raise SystemExit(f"Falló {nombre}: {resultado.stderr or resultado.stdout}")
    reglas = json.loads(resultado_guard.stdout)
    if not reglas or any(item["status"] != "PASS" for item in reglas):
        raise SystemExit("Las políticas Guard no fueron aprobadas.")
    diagrama = XML.parse(RAIZ / "documentacion/diagramas/arquitectura_aws.drawio")
    paginas = diagrama.findall("diagram")
    if len(paginas) != 2:
        raise SystemExit("El diagrama debe contener dos páginas.")
    for pagina in paginas:
        celdas = pagina.findall(".//mxCell")
        identificadores = [celda.attrib["id"] for celda in celdas]
        if len(identificadores) != len(set(identificadores)):
            raise SystemExit("El diagrama tiene identificadores duplicados.")
        for celda in celdas:
            for extremo in ("source", "target"):
                if extremo in celda.attrib and celda.attrib[extremo] not in identificadores:
                    raise SystemExit("El diagrama tiene una conexión sin destino.")
    lineas = [
        ejecutar([lint, "--version"]).stdout.strip(),
        ejecutar([guard, "--version"]).stdout.strip(),
        f"cfn-lint: {len(json.loads(resultado_lint.stdout))} observaciones.",
        f"Guard: {sum(len(item['compliant']) for item in reglas)} reglas aprobadas.",
        "draw.io: dos páginas con identificadores y conexiones válidos.",
        "Validación local; no se crearon recursos ni se llamó a una cuenta AWS.",
    ]
    resumen = "\n".join(lineas) + "\n"
    (EVIDENCIAS / "19-validacion-arquitectura.txt").write_text(resumen)
    print(resumen, end="")


if __name__ == "__main__":
    verificar_arquitectura()
