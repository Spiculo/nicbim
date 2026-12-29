# SPDX-License-Identifier: GPL-3.0-or-later
"""EN/ES message text for agent tool errors and CLI output (D102). Codes and JSON keys stay English."""
import json
import locale
import os
import sys
from pathlib import Path

MESSAGES = {
    "no_model": {"en": "No project is open.", "es": "No hay ningún proyecto abierto."},
    "no_match": {"en": "Nothing matches.", "es": "No hay coincidencias."},
    "bad_input": {"en": "Invalid input.", "es": "Entrada no válida."},
    "bad_length": {"en": "Not a length: {value}", "es": "No es una longitud: {value}"},
    "bridge_error": {"en": "The command failed.", "es": "El comando falló."},
    "not_versioned": {"en": "The project has no version history.", "es": "El proyecto no tiene historial de versiones."},
    "task_busy": {"en": "A task is already open ({title}); finish or abandon it first.",
                  "es": "Ya hay una tarea abierta ({title}); termínala o abandónala primero."},
    "no_task": {"en": "There is no open task.", "es": "No hay ninguna tarea abierta."},
    "ambiguous_task": {"en": "More than one task is open; say which one.",
                       "es": "Hay más de una tarea abierta; indica cuál."},
    "unknown_task": {"en": "Unknown task: {task}", "es": "Tarea desconocida: {task}"},
    "project_locked": {"en": "The project is open in another process.",
                       "es": "El proyecto está abierto en otro proceso."},
    "setting_reserved": {"en": "That setting can only be changed by the user.",
                         "es": "Esa configuración solo la puede cambiar el usuario."},
    "scripts_off": {"en": "Scripts are turned off for this project.",
                    "es": "Los scripts están desactivados en este proyecto."},
    "declined": {"en": "The user declined the change.", "es": "El usuario rechazó el cambio."},
    "needs_app": {"en": "This needs the NicBim app to be running.",
                  "es": "Esto requiere que la aplicación NicBim esté en ejecución."},
    "render_failed": {"en": "The view could not be rendered.", "es": "No se pudo generar la vista."},
    "unknown_tool": {"en": "Unknown tool: {tool}", "es": "Herramienta desconocida: {tool}"},
    "not_found": {"en": "Not found: {what}", "es": "No se encontró: {what}"},
    "no_session": {"en": "No agent session is running for this project.",
                   "es": "No hay ninguna sesión de agente en ejecución para este proyecto."},
    "unknown_session": {"en": "Unknown session: {session}", "es": "Sesión desconocida: {session}"},
    "session_archived": {"en": "That session is archived; restore it before writing.",
                         "es": "Esa sesión está archivada; restáurala antes de escribir."},
    "session_review": {"en": "That session's proposal is waiting for review; confirm before deleting it.",
                       "es": "La propuesta de esa sesión está pendiente de revisión; confirma antes de borrarla."},
    "worktree_failed": {"en": "The session's worktree could not be opened.",
                        "es": "No se pudo abrir el árbol de trabajo de la sesión."},
    "worker_failed": {"en": "The background session for the project failed.",
                      "es": "Falló la sesión en segundo plano del proyecto."},
    # hints for bad_input (catalogue.validate)
    "hint_required": {"en": "Missing {field}.", "es": "Falta {field}."},
    "hint_unknown_field": {"en": "Unknown field {field}.", "es": "Campo desconocido {field}."},
    "hint_type": {"en": "{field} must be {type}.", "es": "{field} debe ser {type}."},
    "hint_enum": {"en": "{field} must be one of: {values}.", "es": "{field} debe ser uno de: {values}."},
    "hint_range": {"en": "{field} must be between {minimum} and {maximum}.",
                   "es": "{field} debe estar entre {minimum} y {maximum}."},
    "hint_form": {"en": "{field} does not have an accepted form.", "es": "{field} no tiene una forma aceptada."},
    "hint_not_versioned": {"en": "Turn on versioning for the project, or start a task with mode \"direct\".",
                           "es": "Activa el historial de versiones del proyecto o inicia una tarea con mode \"direct\"."},
    "hint_no_app": {"en": "The NicBim app binary was not found: build it with `pixi run app-build`, or set "
                           "KIMBIM_APP to its path. SVG needs no binary.",
                    "es": "No se encontró el ejecutable de NicBim: compílalo con `pixi run app-build` o indica su "
                          "ruta en KIMBIM_APP. SVG no necesita el ejecutable."},
    "hint_render": {"en": "The renderer said: {error}. Its log: {log}",
                    "es": "El renderizador respondió: {error}. Su registro: {log}"},
    "warn_snapshot_ignored": {"en": "{fields} only apply to 3D snapshots; ignored.",
                              "es": "{fields} solo se aplican a las capturas 3D; se ignoraron."},
    "warn_no_dimension": {"en": "{label} has no {name} to change; skipped.",
                          "es": "{label} no tiene {name} que cambiar; se omitió."},
    "progress_stalled": {"en": "The model repeated the same calls; stopped it so it does not loop.",
                         "es": "El modelo repitió las mismas llamadas; se detuvo para no entrar en un bucle."},
    "hint_bad_angle": {"en": "{value} is not an angle; use degrees (90, \"90deg\") or \"1.57rad\".",
                       "es": "{value} no es un ángulo; usa grados (90, \"90deg\") o \"1.57rad\"."},
    "hint_bad_property": {"en": "{key} must be \"Pset.Property\".", "es": "{key} debe ser \"Pset.Propiedad\"."},
    "hint_open_step": {"en": "Write tools can't run inside another undo step (a console run or edit() block).",
                       "es": "Las herramientas de escritura no pueden ejecutarse dentro de otro paso de deshacer "
                             "(una ejecución de la consola o un bloque edit())."},
    # CLI output (D102)
    "cli_error": {"en": "kimbim: error: {message}", "es": "kimbim: error: {message}"},
    "cli_warning": {"en": "kimbim: warning: {message}", "es": "kimbim: aviso: {message}"},
    "cli_no_project": {"en": "No project here (no .kimbim folder, and not exactly one .nic file): give --project.",
                       "es": "No hay ningún proyecto aquí (ni carpeta .kimbim ni un único archivo .nic): indica --project."},
    "cli_no_versions": {"en": "no versions yet", "es": "aún no hay versiones"},
    "cli_no_sessions": {"en": "no stored sessions for this project", "es": "no hay sesiones guardadas para este proyecto"},
    "setup_wrote": {"en": "wrote {path}", "es": "escrito {path}"},
    "setup_restart": {"en": "Restart {client} to load the kimbim server.",
                      "es": "Reinicia {client} para que cargue el servidor kimbim."},
    "sum_ok": {"en": "ok", "es": "listo"},
    "sum_items": {"en": "{n} item(s)", "es": "{n} elemento(s)"},
    "sum_no_changes": {"en": "No changes", "es": "Sin cambios"},
    "sum_changed": {"en": "Changed {what}", "es": "Cambiado: {what}"},
    "sum_would": {"en": "Would change ({what}); dry run, nothing changed",
                  "es": "Cambiaría ({what}); simulación, no se cambió nada"},
    "sum_task": {"en": " (task {id}: {status})", "es": " (tarea {id}: {status})"},
    "sum_added": {"en": "{n} added", "es": "{n} añadidos"},
    "sum_modified": {"en": "{n} modified", "es": "{n} modificados"},
    "sum_removed": {"en": "{n} removed", "es": "{n} eliminados"},
    "sum_dims": {"en": "Changed {n} {kind}: {what}", "es": "Cambiados {n} {kind}: {what}"},
    "sum_dims_would": {"en": "Would change {n} {kind}: {what} (dry run)", "es": "Cambiaría {n} {kind}: {what} (simulación)"},
    "sum_renamed": {"en": "Renamed {n} to {name}", "es": "Renombrados {n} a {name}"},
    "sum_renamed_would": {"en": "Would rename {n} to {name} (dry run)", "es": "Renombraría {n} a {name} (simulación)"},
    "sum_moved": {"en": "Moved {n} element(s)", "es": "Movidos {n} elemento(s)"},
    "sum_moved_would": {"en": "Would move {n} element(s) (dry run)", "es": "Movería {n} elemento(s) (simulación)"},
    "sum_deleted": {"en": "Deleted {n} element(s)", "es": "Eliminados {n} elemento(s)"},
    "sum_deleted_would": {"en": "Would delete {n} element(s) (dry run)", "es": "Eliminaría {n} elemento(s) (simulación)"},
    "sum_created": {"en": "Created {kind} {guid}", "es": "Creado {kind} {guid}"},
    "sum_created_would": {"en": "Would create {kind} (dry run)", "es": "Crearía {kind} (simulación)"},
    "sum_task_started": {"en": "Task started: {title} (id {id}, {mode})", "es": "Tarea iniciada: {title} (id {id}, {mode})"},
    "sum_task_finished": {"en": "Task finished: {title} (id {id}, {status})", "es": "Tarea terminada: {title} (id {id}, {status})"},
    "sum_snapshot": {"en": "Snapshot saved: {path}", "es": "Imagen guardada: {path}"},
}

_ORG = _APP = "NicBim"  # app/src/main.cpp


def _prefs_path():
    """Same file as Preferences::defaultPath() (QStandardPaths AppConfigLocation)."""
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Preferences"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / _ORG / _APP / "preferences.json"


def language():
    """"en" or "es": KIMBIM_LANG, the app preference, the system locale, else en."""
    env = os.environ.get("KIMBIM_LANG", "").strip().lower()
    if env[:2] in ("en", "es"):
        return env[:2]
    try:
        pref = str(json.loads(_prefs_path().read_text(encoding="utf-8")).get("language", "")).lower()
        if pref[:2] in ("en", "es"):
            return pref[:2]
    except (OSError, ValueError, AttributeError):
        pass
    try:
        loc = (locale.getlocale()[0] or "").lower()
    except ValueError:
        loc = ""
    return "es" if loc.startswith("es") else "en"


def text(code, **fmt):
    """The message for `code` in the current language; an unknown code returns the code."""
    entry = MESSAGES.get(code)
    if entry is None:
        return code
    s = entry[language()]
    try:
        return s.format(**fmt)
    except (KeyError, IndexError):
        return s
