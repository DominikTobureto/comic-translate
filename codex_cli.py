from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import sys
from pathlib import Path
from typing import Any

SUPPORTED_EXPORT_EXTENSIONS = {".pdf", ".zip", ".cbz", ".cb7"}
SUPPORTED_INPUT_EXTENSIONS = {
    ".bmp",
    ".cb7",
    ".cbr",
    ".cbt",
    ".cbz",
    ".epub",
    ".gif",
    ".jpeg",
    ".jpg",
    ".pdf",
    ".png",
    ".rar",
    ".tar",
    ".tif",
    ".tiff",
    ".webp",
    ".zip",
    ".7z",
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Headless Comic Translate interface for Codex and automation."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    doctor = subparsers.add_parser(
        "doctor", help="Check whether the saved application settings are CLI-ready."
    )
    doctor.add_argument("--json", action="store_true", help="Print JSON only.")

    inspect = subparsers.add_parser(
        "inspect", help="Index inputs and report page counts without translating."
    )
    inspect.add_argument("inputs", nargs="+", type=Path)
    inspect.add_argument("--json", action="store_true", help="Print JSON only.")

    translate = subparsers.add_parser(
        "translate", help="Translate inputs and export a PDF or comic archive."
    )
    translate.add_argument("inputs", nargs="+", type=Path)
    translate.add_argument("--output", type=Path, required=True)
    translate.add_argument("--source", default="English")
    translate.add_argument("--target", default="Russian")
    translate.add_argument("--translator", default="Gemini-3.1-Flash-Lite")
    translate.add_argument("--ocr", default="Default")
    translate.add_argument("--font", default="auto")
    translate.add_argument("--limit", type=int, default=0)
    translate.add_argument("--overwrite", action="store_true")
    translate.add_argument("--extra-context", default="")
    translate.add_argument("--image-input", action="store_true")
    translate.add_argument("--gpu", action="store_true")
    translate.add_argument("--report", type=Path)
    translate.add_argument("--custom-api-url")
    translate.add_argument("--custom-model")
    translate.add_argument(
        "--custom-api-key-env",
        default="COMIC_TRANSLATE_CUSTOM_API_KEY",
        help="Environment variable containing the Custom translator API key.",
    )

    return parser


def resolve_inputs(inputs: list[Path]) -> list[str]:
    resolved: list[str] = []
    for raw_path in inputs:
        path = raw_path.expanduser().resolve()
        if not path.exists():
            raise FileNotFoundError(f"Input does not exist: {path}")
        if path.is_dir():
            files = sorted(
                candidate
                for candidate in path.iterdir()
                if candidate.is_file()
                and candidate.suffix.lower() in SUPPORTED_INPUT_EXTENSIONS
            )
            if not files:
                raise ValueError(f"Input directory has no supported files: {path}")
            resolved.extend(str(candidate) for candidate in files)
        elif path.is_file():
            if path.suffix.lower() not in SUPPORTED_INPUT_EXTENSIONS:
                raise ValueError(f"Unsupported input type: {path.suffix or '<none>'}")
            resolved.append(str(path))
        else:
            raise ValueError(f"Unsupported input path: {path}")
    return resolved


def create_application():
    if (
        "QT_QPA_PLATFORM" not in os.environ
        and sys.platform != "win32"
        and not os.environ.get("DISPLAY")
        and not os.environ.get("WAYLAND_DISPLAY")
    ):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PySide6.QtWidgets import QApplication

    from controller import ComicTranslate

    app = QApplication.instance() or QApplication(["comic-translate-codex"])
    window = ComicTranslate()
    window.hide()
    return app, window


def close_application(app, window) -> None:
    try:
        window._skip_close_prompt = True
        window.close()
    finally:
        try:
            window.shutdown()
        finally:
            app.processEvents()


def combo_values(combo) -> list[str]:
    return [combo.itemText(index) for index in range(combo.count())]


def select_combo_value(
    combo,
    requested: str,
    canonical_by_label: dict[str, str] | None = None,
) -> str:
    requested_folded = requested.casefold()
    canonical_by_label = canonical_by_label or {}

    for index in range(combo.count()):
        label = combo.itemText(index)
        canonical = canonical_by_label.get(label, label)
        if (
            label.casefold() == requested_folded
            or canonical.casefold() == requested_folded
        ):
            combo.setCurrentIndex(index)
            return label

    choices = ", ".join(combo_values(combo))
    raise ValueError(f"Unsupported value '{requested}'. Available values: {choices}")


def choose_font(window, requested: str, target_language: str) -> str:
    combo = window.font_dropdown
    available = combo_values(combo)
    if not available:
        raise RuntimeError("No fonts are available to Comic Translate")

    if requested and requested.casefold() != "auto":
        return select_combo_value(combo, requested)

    target_folded = target_language.casefold()
    if target_folded in {"russian", "русский"}:
        preferred = ["Segoe UI", "Arial", "Noto Sans", "DejaVu Sans"]
    else:
        preferred = ["Arial", "Noto Sans", "DejaVu Sans", "Segoe UI"]

    available_by_folded = {value.casefold(): value for value in available}
    for candidate in preferred:
        matched = available_by_folded.get(candidate.casefold())
        if matched:
            combo.setCurrentText(matched)
            return matched

    combo.setCurrentIndex(0)
    return combo.currentText()


def configure_window(window, args) -> dict[str, str]:
    settings = window.settings_page
    mappings = settings.ui.value_mappings

    source_label = select_combo_value(window.s_combo, args.source)
    target_label = select_combo_value(window.t_combo, args.target)
    translator_label = select_combo_value(
        settings.ui.translator_combo,
        args.translator,
        mappings,
    )
    ocr_label = select_combo_value(
        settings.ui.ocr_combo,
        args.ocr,
        mappings,
    )

    settings.ui.use_gpu_checkbox.setChecked(bool(args.gpu))
    settings.ui.extra_context.setPlainText(args.extra_context)
    settings.ui.image_checkbox.setChecked(bool(args.image_input))
    font = choose_font(window, args.font, args.target)

    translator_canonical = mappings.get(translator_label, translator_label)
    if translator_canonical == "Custom":
        api_key = os.environ.get(args.custom_api_key_env, "")
        if not api_key:
            raise RuntimeError(
                f"Custom translator requires the {args.custom_api_key_env} environment variable"
            )
        if not args.custom_api_url or not args.custom_model:
            raise RuntimeError(
                "Custom translator requires --custom-api-url and --custom-model"
            )
        credentials = settings.ui.credential_widgets
        credentials["Custom_api_key"].setText(api_key)
        credentials["Custom_api_url"].setText(args.custom_api_url)
        credentials["Custom_model"].setText(args.custom_model)
    else:
        from app.account.auth.token_storage import get_token

        if not get_token("access_token"):
            raise RuntimeError(
                "Comic Translate is not signed in. Open the GUI once and sign in "
                "under Settings > Account, then rerun this command."
            )

    return {
        "source": source_label,
        "target": target_label,
        "translator": translator_label,
        "ocr": ocr_label,
        "font": font,
    }


def doctor_payload(window) -> dict[str, Any]:
    from PySide6.QtGui import QGuiApplication

    from app.account.auth.token_storage import get_token
    from modules.utils.device import is_gpu_available

    settings = window.settings_page
    fonts = combo_values(window.font_dropdown)
    return {
        "ready": bool(get_token("access_token")) and bool(fonts),
        "logged_in": bool(settings.is_logged_in()),
        "access_token_present": bool(get_token("access_token")),
        "translator": settings.get_tool_selection("translator"),
        "ocr": settings.get_tool_selection("ocr"),
        "font_count": len(fonts),
        "gpu_available": bool(is_gpu_available()),
        "qt_platform": QGuiApplication.platformName(),
    }


def print_payload(payload: dict[str, Any], json_only: bool) -> None:
    if json_only:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return

    for key, value in payload.items():
        print(f"{key}: {value}")


def command_doctor(args) -> int:
    app, window = create_application()
    try:
        payload = doctor_payload(window)
        print_payload(payload, args.json)
        return 0 if payload["ready"] else 2
    finally:
        close_application(app, window)


def command_inspect(args) -> int:
    paths = resolve_inputs(args.inputs)
    app, window = create_application()
    try:
        output_capture = contextlib.redirect_stdout(io.StringIO())
        output_context = output_capture if args.json else contextlib.nullcontext()
        with output_context:
            prepared = window.file_handler.prepare_files(paths)
        archives = [
            {
                "path": entry["archive_path"],
                "pages": len(entry["extracted_images"]),
            }
            for entry in window.file_handler.archive_info
        ]
        payload = {
            "inputs": paths,
            "prepared_pages": len(prepared),
            "archives": archives,
            "direct_files": len(prepared) - sum(item["pages"] for item in archives),
        }
        print_payload(payload, args.json)
        return 0
    finally:
        close_application(app, window)


def default_report_path(output: Path) -> Path:
    return output.with_name(f"{output.stem}.report.json")


def command_translate(args) -> int:
    paths = resolve_inputs(args.inputs)
    output = args.output.expanduser().resolve()
    if output.suffix.lower() not in SUPPORTED_EXPORT_EXTENSIONS:
        allowed = ", ".join(sorted(SUPPORTED_EXPORT_EXTENSIONS))
        raise ValueError(f"Output must use one of these extensions: {allowed}")
    if output.exists() and not args.overwrite:
        raise FileExistsError(
            f"Output already exists: {output}. Use --overwrite to replace it."
        )
    output.parent.mkdir(parents=True, exist_ok=True)

    app, window = create_application()
    report: dict[str, Any] = {
        "status": "failed",
        "inputs": paths,
        "requested_output": str(output),
    }

    try:
        selections = configure_window(window, args)
        report["settings"] = selections

        first_image = window.image_ctrl.load_initial_image(paths)
        if not window.image_files or first_image is None:
            raise RuntimeError("No readable image pages were found")

        if args.limit < 0:
            raise ValueError("--limit cannot be negative")
        if args.limit:
            window.image_files = window.image_files[: args.limit]
            window.file_handler.file_paths = list(window.image_files)

        window.image_ctrl.on_initial_image_loaded(first_image)
        window.curr_img_idx = 0

        for image_path in window.image_files:
            state = window.image_states[image_path]
            state["source_lang"] = args.source
            state["target_lang"] = args.target

        window.batch_report_ctrl.start_batch_report(window.image_files)
        window._batch_active = True
        try:
            window.pipeline.batch_process(window.image_files)
        finally:
            window._batch_active = False

        batch_report = window.batch_report_ctrl.finalize_batch_report(False)
        window.image_ctrl.save_current_image_state()
        all_states = window.project_ctrl._build_all_pages_current_state()
        chapter_names = {
            path: str(window.image_states[path].get("export_group_name") or output.stem)
            for path in window.image_files
        }
        export_plan = window.project_ctrl._build_export_plan(
            str(output),
            chapter_names,
        )
        existing_plan_outputs = [
            str(Path(item["output_path"]).resolve())
            for item in export_plan
            if Path(item["output_path"]).exists()
        ]
        if existing_plan_outputs and not args.overwrite:
            raise FileExistsError(
                "Export targets already exist: "
                + ", ".join(existing_plan_outputs)
                + ". Use --overwrite to replace them."
            )
        window.project_ctrl.save_and_make_worker(export_plan, all_states)

        output_files = [
            str(Path(item["output_path"]).resolve()) for item in export_plan
        ]
        missing_outputs = [path for path in output_files if not Path(path).is_file()]
        if missing_outputs:
            raise RuntimeError(f"Export did not create: {missing_outputs}")

        skipped_count = int((batch_report or {}).get("skipped_count", 0))
        report.update(
            {
                "status": "completed" if skipped_count == 0 else "partial",
                "prepared_pages": len(window.image_files),
                "output_files": output_files,
                "batch_report": batch_report,
            }
        )

        report_path = (
            args.report.expanduser().resolve()
            if args.report
            else default_report_path(output)
        )
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )

        print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
        return 0 if skipped_count == 0 else 3
    except Exception as error:  # noqa: BLE001 - CLI must serialize fatal errors.
        report["error"] = f"{type(error).__name__}: {error}"
        print(json.dumps(report, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1
    finally:
        close_application(app, window)


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    try:
        if args.command == "doctor":
            return command_doctor(args)
        if args.command == "inspect":
            return command_inspect(args)
        if args.command == "translate":
            return command_translate(args)
    except Exception as error:  # noqa: BLE001 - top-level CLI error boundary.
        print(
            json.dumps(
                {
                    "status": "failed",
                    "error": f"{type(error).__name__}: {error}",
                },
                ensure_ascii=False,
                indent=2,
            ),
            file=sys.stderr,
        )
        return 1

    parser.error(f"Unknown command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
