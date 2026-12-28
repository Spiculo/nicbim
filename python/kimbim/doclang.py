# SPDX-License-Identifier: GPL-3.0-or-later
"""The language of what NicBim writes on sheets (D400): table titles, headings, totals and the title block's
own words, from the `document_language` project setting. The user's own texts are never changed."""
from __future__ import annotations

LANGUAGES = ("en", "es")
_ES = {
    # schedule headings
    "Name": "Nombre", "Mark": "Marca", "Long name": "Nombre largo", "Description": "Descripción", "Object type": "Tipo de objeto",
    "Predefined type": "Tipo predefinido", "Class": "Clase", "Type": "Tipo", "Level": "Nivel", "Building material": "Material",
    "Key": "Clave", "Key schedule": "Tabla de claves", "Length": "Longitud", "Height": "Altura", "Width": "Ancho",
    "Thickness": "Espesor", "Perimeter": "Perímetro", "Area": "Superficie", "Sill height": "Antepecho",
    "Inside face length": "Longitud cara interior", "Outside face length": "Longitud cara exterior", "Gross area": "Sup. bruta",
    "Gross side area": "Sup. lateral bruta", "Net side area": "Sup. lateral neta", "Opening area": "Sup. de huecos",
    "Surface area": "Sup. exterior", "Volume": "Volumen", "Gross volume": "Volumen bruto", "Count": "Uds.", "Net area": "Sup. neta",
    "Openings": "Huecos", "Section area": "Sección", "Number": "Número", "Original element": "Elemento original",
    "Insulation (m)": "Aislamiento (m)", "Insulation material": "Material aislante", "Flow (L/s)": "Caudal (L/s)",
    "Velocity (m/s)": "Velocidad (m/s)", "Pressure drop (Pa)": "Pérdida de carga (Pa)", "Nominal size": "Tamaño nominal",
    "Diameter": "Diámetro", "Loading units": "Unidades de carga", "Discharge units": "Unidades de descarga",
    "Design flow (L/s)": "Caudal de cálculo (L/s)", "Power (VA)": "Potencia (VA)", "Load class": "Clase de carga",
    "Utilisation": "Utilización", "Governing": "Comprobación", "Status": "Estado", "Deflection": "Flecha",
    "Deflection limit": "Límite de flecha", "Unit price": "Precio unitario", "Unit": "Unidad", "Cost": "Importe", "Kind": "Partida",
    "Total": "Total", "Yes": "Sí", "No": "No", "(continued)": "(continuación)",
    # tables
    "Walls": "Muros", "Curtain walls": "Muros cortina", "Slabs": "Losas", "Roofs": "Cubiertas",
    "Finishes and ceilings": "Acabados y techos", "Columns": "Pilares", "Beams": "Vigas", "Members and plates": "Perfiles y placas",
    "Foundations": "Cimentación", "Stairs, ramps and railings": "Escaleras, rampas y barandillas", "Doors": "Puertas",
    "Windows": "Ventanas", "Building materials": "Materiales de construcción", "Rooms": "Zonas", "Ducts": "Conductos",
    "Pipes": "Tuberías", "Fixtures, terminals and devices": "Aparatos, terminales y mecanismos", "Furniture": "Mobiliario",
    "Cost summary": "Resumen de costes", "Other": "Otros", "Quantities": "Mediciones", "pcs": "ud.",
    "Drawing list": "Lista de planos", "Sheet list": "Lista de láminas", "Revision schedule": "Tabla de revisiones", "Table": "Tabla",
    "Drawing": "Plano", "Scale": "Escala", "Sheet": "Lámina", "Rev": "Rev.", "Date": "Fecha", "Sheets": "Láminas", "Title": "Título",
    "Paper": "Papel",
}


def language() -> str:
    from . import settings

    return str(settings.current().get("document_language") or "en")


def t(text: str) -> str:
    """A NicBim text in the documents' language; anything else as it is."""
    return _ES.get(text, text) if language() == "es" else text
