"""Pass 7 calibrated Pick 3 five-panel printing."""
import hashlib
import json
import math
import subprocess
from pathlib import Path

from reportlab.lib.units import inch, mm
from reportlab.pdfgen import canvas

from .calibration import load_mapping
from .global_options import mapping_summary
from .models import validate_slip
from .play_mapping import resolve_fields
from .slip_geometry import load_corners, scan_to_slip

PRINTER = "Brother_MFC_9130CW"
EXPECTED_SHA256 = (
    "a7f325cc90506de810e0d2dc62f00b84606db37397e314f623173a310cf3f849"
)
COORDINATE_SYSTEM = (
    "absolute mm from original mapping; positive X right, positive Y up"
)

WIDTH = 3.25 * inch
HEIGHT = 8.5 * inch
SIDE = 1.7 * mm

def calibration_paths():
    """Resolve portable, repository-owned Cash 3 assets."""
    root = Path(__file__).resolve().parents[2]
    mapping = root / "maps/cash3/field-map-231.json"
    corners = root / "maps/pick3-slip-corners.json"
    offsets = root / "maps/cash3/pass7-field-offsets.json"
    return mapping, corners, offsets


def calibrated_positions():
    mapping, corners_path, offsets_path = calibration_paths()

    for path in (mapping, corners_path, offsets_path):
        if not path.is_file():
            raise ValueError(f"Missing calibration file: {path}")

    raw = offsets_path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != EXPECTED_SHA256:
        raise ValueError("Pass 7 calibration hash mismatch")

    profile = json.loads(raw)

    if (
        profile.get("complete") is not True
        or profile.get("measured") != 231
        or profile.get("total") != 231
        or profile.get("coordinate_system") != COORDINATE_SYSTEM
    ):
        raise ValueError("Invalid Pass 7 calibration profile")

    # LOTTERYDASH_05G_PORTABLE_CALIBRATION
    # Historical original_mapping is machine-specific metadata.
    # Validate the actual production mapping bytes instead.
    manifest_path = mapping.parent / "calibration-manifest.json"
    manifest = json.loads(manifest_path.read_text())

    if manifest.get("game") != "pick3":
        raise ValueError("Invalid calibration game")

    if manifest.get("field_count") != 231:
        raise ValueError("Invalid calibration field count")

    if manifest.get("mapping_file") != mapping.name:
        raise ValueError("Invalid production mapping filename")

    if manifest.get("offsets_file") != offsets_path.name:
        raise ValueError("Invalid production offsets filename")

    if hashlib.sha256(mapping.read_bytes()).hexdigest() != (
        manifest.get("mapping_sha256")
    ):
        raise ValueError("Production mapping hash mismatch")

    if hashlib.sha256(raw).hexdigest() != (
        manifest.get("offsets_sha256")
    ):
        raise ValueError("Production offsets hash mismatch")

    points = load_mapping(mapping)
    if not mapping_summary(points)["complete"]:
        raise ValueError("Original 231-field mapping incomplete")

    offsets = profile["field_offsets_mm"]
    if set(offsets) != set(points):
        raise ValueError("Calibration field mismatch")

    corners = load_corners(corners_path)
    result = {}
    half = SIDE / 2

    for field, point in points.items():
        delta = offsets[field]

        if (
            not isinstance(delta, list)
            or len(delta) != 2
            or any(
                type(value) not in (int, float)
                or not math.isfinite(value)
                for value in delta
            )
        ):
            raise ValueError(f"Invalid offset: {field}")

        u, v = scan_to_slip(point, corners)
        x = u * WIDTH + delta[0] * mm
        y = (1 - v) * HEIGHT + delta[1] * mm

        if not (half <= x <= WIDTH-half and half <= y <= HEIGHT-half):
            raise ValueError(f"Out-of-bounds field: {field}")

        result[field] = (x, y)

    return result

def selected_fields(plays, positions, global_options=None):
    validate_slip(plays)

    mapping, _, _ = calibration_paths()
    original = load_mapping(mapping)
    selected = set()

    for index, play in enumerate(plays):
        panel = 'abcde'[index]
        if play.mode == 'void':
            selected.add(f'{panel}.num.VOID')
            continue
        if play.mode == 'qp':
            selected.add(f'{panel}.num.QP')
            for field in (f'{panel}.type.{ {"straight":"str", "box":"box", "straight_box":"str-box", "combo":"combo", "front_pair":"front-pair", "back_pair":"back-pair"}[play.play_type.value]}',
                          f'{panel}.amount.{"1-dollar" if str(play.amount) == "1.00" else "half-dollar"}',
                          f'{panel}.draw-time.{ {"midday":"mid", "evening":"eve", "both":"both"}[play.draw.value]}'):
                selected.add(field)
            continue
        found, missing = resolve_fields(play, 'ABCDE'[index], original)
        missing = [field for field in missing if not field.endswith('.fireball')]
        if missing:
            raise ValueError('Missing mapped fields: ' + ', '.join(missing))
        selected.update(found)
    options = global_options or {}
    days = int(options.get('days', 1))
    if days not in range(1, 15):
        raise ValueError('Invalid DAYS selection')
    if days > 1:
        selected.add(f'global.days.{days}')
    if options.get('fireball', False) or any(play.fireball for play in plays):
        selected.add('global.fireball')
    qp = str(options.get('quick_picks', 'none'))
    if qp not in ('none', '5', '10'):
        raise ValueError('Invalid global QP selection')
    if qp != 'none':
        selected.add(f'global.quick-picks.{qp}-dollar')

    if not selected.issubset(positions):
        raise ValueError("Calibrated fields missing")

    return selected

def render(plays, destination, global_options=None):
    positions = calibrated_positions()
    selected = selected_fields(plays, positions, global_options)

    target = Path(destination)
    target.parent.mkdir(parents=True, exist_ok=True)

    pdf = canvas.Canvas(
        str(target),
        pagesize=(WIDTH, HEIGHT)
    )
    pdf.setTitle("LotteryDash Pick 3 Pass 7 Calibrated")
    pdf.setFillColorRGB(0, 0, 0)

    half = SIDE / 2

    for field in sorted(selected):
        x, y = positions[field]
        pdf.rect(
            x-half, y-half,
            SIDE, SIDE,
            fill=1, stroke=0
        )

    pdf.save()
    return target, len(selected)

def submit(pdf_path):
    command = [
        "lp",
        "-d", PRINTER,
        "-n", "1",
        "-o", "media=Custom.3.25x8.5in",
        "-o", "InputSlot=Manual",
        "-o", "print-scaling=none",
        "-o", "sides=one-sided",
        str(Path(pdf_path).resolve()),
    ]

    result = subprocess.run(
        command,
        check=True,
        capture_output=True,
        text=True,
        timeout=45
    )
    return result.stdout.strip()
