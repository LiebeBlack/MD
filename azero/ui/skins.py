"""Página Skins: vista previa isométrica, editor de textura y biblioteca.

El editor trabaja siempre sobre una textura de 64x64 (las skins clásicas de
64x32 se expanden al cargarlas: los brazos y piernas izquierdos se copian
espejados de los derechos, como hace el propio juego). La vista previa
proyecta cada caja del personaje en isométrico y mapea la región de textura
correspondiente sobre cada cara con ``QTransform.quadToQuad``.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .main_window import MainWindow

from PyQt6.QtCore import (QBuffer, QByteArray, QIODevice, QPointF, QRect,
                          QRectF, Qt, QTimer, pyqtSignal)
from PyQt6.QtGui import (QColor, QImage, QPainter, QPen, QPolygonF,
                         QRadialGradient, QTransform)
from PyQt6.QtWidgets import (QColorDialog, QComboBox, QFileDialog,
                             QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                             QMessageBox, QSizePolicy, QVBoxLayout, QWidget)

from .. import paths, skins
from ..workers import SkinWorker
from . import theme
from .widgets import (Card, PageHeader, Pill, ScrollPage,
                      faint_label, list_row, make_button, muted_label,
                      repolish, section_label)

SKIN_PX = 64
_COS30 = 0.8660254
_SIN30 = 0.5

# Regiones de la textura 64x64 (x, y, ancho, alto) por cara.
_FACE = {
    "torso": {"front": (20, 20, 8, 12), "right": (28, 20, 4, 12),
              "top": (20, 16, 8, 4)},
    "head": {"front": (8, 8, 8, 8), "right": (16, 8, 8, 8),
             "top": (8, 0, 8, 8)},
    "arm_r": {"front": (44, 20, 4, 12), "right": (48, 20, 4, 12),
              "top": (44, 16, 4, 4)},
    "arm_l": {"front": (36, 52, 4, 12), "right": (40, 52, 4, 12),
              "top": (36, 48, 4, 4)},
    "leg_r": {"front": (4, 20, 4, 12), "right": (8, 20, 4, 12),
              "top": (4, 16, 4, 4)},
    "leg_l": {"front": (20, 52, 4, 12), "right": (24, 52, 4, 12),
              "top": (20, 48, 4, 4)},
}

# La mitad superior de una skin clasica (64x32) se copia aqui: las skins
# modernas guardan miembros izquierdos en las filas 32-63.
_LEGACY_LEFT_COPIES = (
    ((4, 16, 4, 4), (20, 48)),      # pierna izq: superior
    ((8, 16, 4, 4), (24, 48)),      # pierna izq: inferior
    ((0, 20, 4, 12), (16, 52)),     # pierna izq: cara derecha
    ((4, 20, 4, 12), (20, 52)),     # pierna izq: delantera
    ((8, 20, 4, 12), (24, 52)),     # pierna izq: cara izquierda
    ((12, 20, 4, 12), (28, 52)),    # pierna izq: trasera
    ((44, 16, 4, 4), (36, 48)),     # brazo izq: superior
    ((48, 16, 4, 4), (40, 48)),     # brazo izq: inferior
    ((40, 20, 4, 12), (32, 52)),    # brazo izq: cara derecha
    ((44, 20, 4, 12), (36, 52)),    # brazo izq: delantera
    ((48, 20, 4, 12), (40, 52)),    # brazo izq: cara izquierda
    ((52, 20, 4, 12), (44, 52)),    # brazo izq: trasera
)


# ------------------------------------------------------------------ texturas
def _blank_skin() -> QImage:
    image = QImage(SKIN_PX, SKIN_PX, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    return image


def expand_legacy(image: QImage) -> QImage:
    """Convierte 64x32 en 64x64 completando los miembros izquierdos."""
    if image.height() != skins.SIZE_LEGACY[1]:
        return image
    source = image.convertToFormat(QImage.Format.Format_ARGB32)
    target = _blank_skin()
    painter = QPainter(target)
    painter.drawImage(QRect(0, 0, SKIN_PX, 32), source,
                      QRect(0, 0, SKIN_PX, 32))
    for (sx, sy, sw, sh), (dx, dy) in _LEGACY_LEFT_COPIES:
        piece = source.copy(QRect(sx, sy, sw, sh)).mirrored(True, False)
        painter.drawImage(QRect(dx, dy, sw, sh), piece)
    painter.end()
    return target


def _fill(image: QImage, rect: tuple, color: str) -> None:
    painter = QPainter(image)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
    painter.fillRect(QRect(*rect), QColor(color))
    painter.end()


def default_skin() -> QImage:
    """Skin inicial neutra para que la vista previa nunca salga vacía."""
    hair, skin_tone = "#4A2E1B", "#E0AC69"
    shirt, pants, shoes = "#1F6FD0", "#2E3A59", "#333333"
    image = _blank_skin()

    head = _FACE["head"]
    _fill(image, head["front"], skin_tone)
    _fill(image, head["right"], hair)
    _fill(image, head["top"], hair)
    _fill(image, (24, 8, 8, 8), hair)       # nuca
    _fill(image, (16, 8, 8, 8), hair)       # perfil izquierdo
    _fill(image, (16, 0, 8, 8), skin_tone)  # cuello

    torso = _FACE["torso"]
    for rect in (torso["front"], torso["right"], torso["top"],
                 (28, 20, 4, 12), (32, 20, 8, 12), (28, 16, 8, 4)):
        _fill(image, rect, shirt)

    # Brazos: manga corta y manos de piel.
    for face in ("arm_r", "arm_l"):
        for rect in _FACE[face].values():
            _fill(image, rect, skin_tone)
        front = _FACE[face]["front"]
        _fill(image, (front[0], front[1], front[2], 4), shirt)
        _fill(image, (front[0], front[1] + 4, front[2], 8), skin_tone)

    for face in ("leg_r", "leg_l"):
        for rect in _FACE[face].values():
            _fill(image, rect, pants)
        front = _FACE[face]["front"]
        _fill(image, (front[0], front[1] + 10, front[2], 2), shoes)

    _fill(image, (9, 12, 2, 1), "#2A2A2A")
    _fill(image, (13, 12, 2, 1), "#2A2A2A")
    _fill(image, (11, 14, 2, 1), "#A9724B")
    return image


# ------------------------------------------------------------- vista previa
def _parts(slim: bool) -> list[dict]:
    arm_w = 3 if slim else 4
    parts = [
        {"key": "leg_r", "x": -2.0, "z": 0.0, "w": 4, "d": 4,
         "y0": 0.0, "h": 12},
        {"key": "leg_l", "x": 2.0, "z": 0.0, "w": 4, "d": 4,
         "y0": 0.0, "h": 12},
        {"key": "torso", "x": 0.0, "z": 0.0, "w": 8, "d": 4,
         "y0": 12.0, "h": 12},
        {"key": "arm_r", "x": -(4 + arm_w / 2), "z": 0.0, "w": arm_w,
         "d": 4, "y0": 12.0, "h": 12},
        {"key": "arm_l", "x": 4 + arm_w / 2, "z": 0.0, "w": arm_w,
         "d": 4, "y0": 12.0, "h": 12},
        {"key": "head", "x": 0.0, "z": 0.0, "w": 8, "d": 8,
         "y0": 24.0, "h": 8},
    ]
    for part in parts:
        part["faces"] = _FACE[part["key"]]
    return parts


def _project(x: float, y: float, z: float) -> QPointF:
    return QPointF((x - z) * _COS30, (x + z) * _SIN30 - y)


def _corners(part: dict) -> list[tuple[float, float, float]]:
    hw, hd = part["w"] / 2, part["d"] / 2
    y0, y1 = part["y0"], part["y0"] + part["h"]
    x, z = part["x"], part["z"]
    return [(x - hw, y0, z - hd), (x + hw, y0, z - hd),
            (x + hw, y1, z - hd), (x - hw, y1, z - hd),
            (x - hw, y0, z + hd), (x + hw, y0, z + hd),
            (x + hw, y1, z + hd), (x - hw, y1, z + hd)]


class SkinPreview(QWidget):
    """Vista isometrica del personaje con la skin actual."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._image = default_skin()
        self._slim = False
        self.setMinimumHeight(320)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,
                           QSizePolicy.Policy.Expanding)
        self.setAccessibleName("Vista previa del personaje")

    def set_skin(self, image: QImage | None, slim: bool = False) -> None:
        self._image = image if image is not None else default_skin()
        self._slim = slim
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - API de Qt
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        # Nada de suavizado de texturas: una skin es arte de pixel y suave
        # la deja borrosa. Cada texel se pinta nitido (nearest neighbour).
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform,
                              False)

        # Halo suave detrás del personaje: da profundidad sin recargar.
        glow = QRadialGradient(
            QPointF(self.width() / 2.0, self.height() * 0.46),
            max(self.width(), self.height()) * 0.42)
        inner = QColor(theme.COLORS["ACCENT"])
        inner.setAlpha(26)
        outer = QColor(theme.COLORS["ACCENT"])
        outer.setAlpha(0)
        glow.setColorAt(0.0, inner)
        glow.setColorAt(1.0, outer)
        painter.fillRect(self.rect(), glow)

        parts = _parts(self._slim)

        points = [_project(*corner)
                  for part in parts for corner in _corners(part)]
        left = min(point.x() for point in points)
        right = max(point.x() for point in points)
        top = min(point.y() for point in points)
        bottom = max(point.y() for point in points)
        span = QRectF(left, top, max(right - left, 1.0),
                      max(bottom - top, 1.0))

        area = QRectF(self.rect()).adjusted(14, 12, -14, -14)
        if area.width() < 10 or area.height() < 10:
            painter.end()
            return
        scale = min(area.width() / span.width(),
                    area.height() / span.height())
        # Escala alineada a la rejilla fisica del monitor: todos los texeles
        # miden lo mismo y el personaje no "vibra" ni se ve irregular.
        ratio = self.devicePixelRatioF() or 1.0
        if scale * ratio >= 1.0:
            scale = round(scale * ratio) / ratio
        center = area.center()
        painter.translate(round(center.x() * ratio) / ratio,
                          round(center.y() * ratio) / ratio)
        painter.scale(scale, scale)
        painter.translate(-span.center())

        # Sombra de contacto bajo los pies (dos capas: da volumen).
        feet = _project(0.0, 0.0, 0.0)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 18))
        painter.drawEllipse(QRectF(feet.x() - 14, feet.y() - 2.2, 28, 4.6))
        painter.setBrush(QColor(0, 0, 0, 40))
        painter.drawEllipse(QRectF(feet.x() - 9, feet.y() - 1.4, 18, 3.0))

        for part in parts:
            self._draw_part(painter, part)
        painter.end()

    def _draw_part(self, painter: QPainter, part: dict) -> None:
        x, z = part["x"], part["z"]
        hw, hd = part["w"] / 2, part["d"] / 2
        y0, y1 = part["y0"], part["y0"] + part["h"]
        faces = part["faces"]

        self._draw_face(painter, faces["top"], [
            (x - hw, y1, z - hd), (x + hw, y1, z - hd),
            (x + hw, y1, z + hd), (x - hw, y1, z + hd)], 30)
        self._draw_face(painter, faces["right"], [
            (x + hw, y1, z - hd), (x + hw, y1, z + hd),
            (x + hw, y0, z + hd), (x + hw, y0, z - hd)], 48)
        self._draw_face(painter, faces["front"], [
            (x - hw, y1, z + hd), (x + hw, y1, z + hd),
            (x + hw, y0, z + hd), (x - hw, y0, z + hd)], 0)

    def _draw_face(self, painter: QPainter, rect: tuple,
                   corners: list[tuple[float, float, float]],
                   shade: int) -> None:
        sx, sy, sw, sh = rect
        source = QPolygonF([
            QPointF(sx, sy), QPointF(sx + sw, sy),
            QPointF(sx + sw, sy + sh), QPointF(sx, sy + sh),
        ])
        target = QPolygonF([_project(*corner) for corner in corners])
        transform = QTransform()
        if not QTransform.quadToQuad(source, target, transform):
            return
        painter.save()
        painter.setTransform(transform, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform,
                              False)
        painter.drawImage(QRectF(sx, sy, sw, sh), self._image,
                          QRectF(sx, sy, sw, sh))
        painter.restore()
        if shade:
            painter.save()
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, shade))
            painter.drawPolygon(target)
            painter.restore()


# ------------------------------------------------------------------ editor
class SkinAtlas(QWidget):
    """Textura ampliada donde se pinta píxel a píxel."""

    changed = pyqtSignal()

    MAX_UNDO = 24

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._image = default_skin()
        self._color = QColor("#0F6CBD")
        self._brush = 1
        self._erasing = False
        self._undo: list[QImage] = []
        self._redo: list[QImage] = []
        self._last: tuple[int, int] | None = None
        self._hover: tuple[int, int] | None = None
        self._drawing = False
        self._zoom = 6
        self.setFixedSize(SKIN_PX * self._zoom, SKIN_PX * self._zoom)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setMouseTracking(True)
        self.setAccessibleName("Editor de textura de la skin")

    # -------------------------------------------------------------- estado
    def _fit_zoom(self) -> None:
        """Zoom entero que aprovecha el widget sin dejar margenes."""
        span = max(1, min(self.width(), self.height()))
        self._zoom = max(2, span // SKIN_PX)

    def resizeEvent(self, event) -> None:  # noqa: N802 - API de Qt
        super().resizeEvent(event)
        self._fit_zoom()

    def set_image(self, image: QImage) -> None:
        self._image = image.convertToFormat(QImage.Format.Format_ARGB32)
        self._undo.clear()
        self._redo.clear()
        self.update()

    def image(self) -> QImage:
        return self._image

    def color(self) -> QColor:
        return QColor(self._color)

    def set_color(self, color: QColor) -> None:
        self._color = QColor(color)
        self._erasing = False

    def set_brush(self, size: int) -> None:
        self._brush = max(1, min(4, int(size)))

    def set_erasing(self, erasing: bool) -> None:
        self._erasing = bool(erasing)

    def is_erasing(self) -> bool:
        return self._erasing

    def can_undo(self) -> bool:
        return bool(self._undo)

    def can_redo(self) -> bool:
        return bool(self._redo)

    def undo(self) -> None:
        if not self._undo:
            return
        self._redo.append(self._image.copy())
        self._image = self._undo.pop()
        self.update()
        self.changed.emit()

    def redo(self) -> None:
        if not self._redo:
            return
        self._undo.append(self._image.copy())
        self._image = self._redo.pop()
        self.update()
        self.changed.emit()

    # ------------------------------------------------------------- pintado
    def _pixel_at(self, pos) -> tuple[int, int] | None:
        x = int(pos.x() / self._zoom)
        y = int(pos.y() / self._zoom)
        if 0 <= x < SKIN_PX and 0 <= y < SKIN_PX:
            return x, y
        return None

    def _paint_pixel(self, x: int, y: int) -> None:
        painter = QPainter(self._image)
        painter.setCompositionMode(
            QPainter.CompositionMode.CompositionMode_Source)
        offset = self._brush // 2
        brush = QRect(x - offset, y - offset, self._brush, self._brush)
        if self._erasing:
            painter.fillRect(brush, Qt.GlobalColor.transparent)
        else:
            painter.fillRect(brush, self._color)
        painter.end()

    def _paint_line(self, start: tuple[int, int],
                    end: tuple[int, int]) -> None:
        (x0, y0), (x1, y1) = start, end
        dx = abs(x1 - x0)
        dy = -abs(y1 - y0)
        step_x = 1 if x0 < x1 else -1
        step_y = 1 if y0 < y1 else -1
        error = dx + dy
        while True:
            self._paint_pixel(x0, y0)
            if x0 == x1 and y0 == y1:
                break
            twice = 2 * error
            if twice >= dy:
                error += dy
                x0 += step_x
            if twice <= dx:
                error += dx
                y0 += step_y

    def _begin(self) -> None:
        self._undo.append(self._image.copy())
        del self._undo[:-self.MAX_UNDO]
        self._redo.clear()

    def mousePressEvent(self, event) -> None:  # noqa: N802 - API de Qt
        if event.button() not in (Qt.MouseButton.LeftButton,
                                  Qt.MouseButton.RightButton):
            return
        pixel = self._pixel_at(event.position())
        if pixel is None:
            return
        self._begin()
        self._drawing = True
        previous = self._erasing
        if event.button() == Qt.MouseButton.RightButton:
            self._erasing = True
        self._paint_pixel(*pixel)
        self._erasing = previous
        self._last = pixel
        self.update()
        self.changed.emit()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 - API de Qt
        pixel = self._pixel_at(event.position())
        if pixel != self._hover:
            self._hover = pixel
            self.update()
        if not self._drawing:
            return
        if pixel is None or pixel == self._last:
            return
        previous = self._erasing
        if event.buttons() & Qt.MouseButton.RightButton:
            self._erasing = True
        self._paint_line(self._last or pixel, pixel)
        self._erasing = previous
        self._last = pixel
        self.update()
        self.changed.emit()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 - API de Qt
        self._drawing = False
        self._last = None

    def leaveEvent(self, event) -> None:  # noqa: N802 - API de Qt
        if self._hover is not None:
            self._hover = None
            self.update()
        super().leaveEvent(event)

    # -------------------------------------------------------------- dibujo
    def paintEvent(self, event) -> None:  # noqa: N802 - API de Qt
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(theme.COLORS["SURFACE_ALT"]))
        # Tablero de ajedrez: así se ven los píxeles borrados (transparentes),
        # que antes se confundían con el fondo del panel.
        cell = max(6, int(self._zoom))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 16))
        rows = range(0, self.height(), cell)
        columns = range(0, self.width(), cell)
        for row_index, top in enumerate(rows):
            for column_index, left in enumerate(columns):
                if (row_index + column_index) % 2 == 0:
                    painter.drawRect(QRect(left, top, cell, cell))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        size = SKIN_PX * self._zoom
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform,
                              False)
        painter.drawImage(QRectF(0, 0, size, size), self._image)

        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        if self._zoom >= 4:
            painter.setPen(QPen(QColor(0, 0, 0, 26), 1))
            for index in range(1, SKIN_PX):
                offset = index * self._zoom + 0.5
                painter.drawLine(QPointF(offset, 0), QPointF(offset, size))
                painter.drawLine(QPointF(0, offset), QPointF(size, offset))
        painter.setPen(QPen(QColor(theme.COLORS["BORDER_STRONG"]), 1))
        for index in range(0, SKIN_PX + 1, 8):
            offset = index * self._zoom + 0.5
            painter.drawLine(QPointF(offset, 0), QPointF(offset, size))
            painter.drawLine(QPointF(0, offset), QPointF(size, offset))
        if self._hover is not None:
            hover_x, hover_y = self._hover
            painter.setPen(QPen(QColor(theme.COLORS["ACCENT"]), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(QRectF(hover_x * self._zoom + 1,
                                    hover_y * self._zoom + 1,
                                    self._zoom - 2, self._zoom - 2))
        painter.setPen(QPen(QColor(theme.COLORS["BORDER"]), 1))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
        painter.end()


# -------------------------------------------------------------------- pagina
def png_bytes(image: QImage) -> bytes:
    """PNG en memoria (el QByteArray debe sobrevivir al QBuffer)."""
    payload = QByteArray()
    buffer = QBuffer(payload)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    buffer.close()
    return bytes(payload)


class SkinsPage(ScrollPage):
    def __init__(self, shell: "MainWindow") -> None:
        super().__init__()
        self.shell = shell
        self._image = default_skin()
        self._name = "Mi skin"
        self._worker: SkinWorker | None = None
        self._dirty = False
        self._path = ""
        self._game_enabled = False
        self._game_stale = False
        self._persist_timer = QTimer(self)
        self._persist_timer.setSingleShot(True)
        self._persist_timer.setInterval(900)
        self._persist_timer.timeout.connect(self.save_if_dirty)
        self._build()
        self._load_initial()

    # ---------------------------------------------------------------- UI
    def _build(self) -> None:
        self.body.addWidget(PageHeader(
            "Skins",
            "Diseña, edita y aplica la skin de tu personaje."))

        columns = QHBoxLayout()
        columns.setSpacing(theme.COLUMN_GAP)
        left = QVBoxLayout()
        left.setSpacing(theme.CARD_SPACING)
        left.addWidget(self._preview_card())
        # La biblioteca rellena el hueco bajo la vista previa (antes la
        # columna izquierda acababa a media altura y sobraba espacio).
        left.addWidget(self._library_card(), 1)
        columns.addLayout(left, 5)

        right = QVBoxLayout()
        right.setSpacing(theme.CARD_SPACING)
        right.addWidget(self._editor_card())
        right.addWidget(self._apply_card())
        right.addWidget(self._offline_card())
        columns.addLayout(right, 6)
        self.body.addLayout(columns)

    def _preview_card(self) -> Card:
        card = Card()
        head = QHBoxLayout()
        head.addWidget(section_label("Vista previa"))
        head.addStretch(1)
        self.size_pill = Pill("64x64", accent=True)
        head.addWidget(self.size_pill)
        card.body.addLayout(head)

        self.preview = SkinPreview()
        card.body.addWidget(self.preview, 1)

        model_row = QHBoxLayout()
        model_row.setSpacing(8)
        model_row.addWidget(muted_label("Modelo"))
        self.model_classic = make_button(
            "Clásico", "segment", "Brazos de 4 px",
            lambda: self._set_model(skins.MODEL_CLASSIC))
        self.model_slim = make_button(
            "Slim", "segment", "Brazos de 3 px",
            lambda: self._set_model(skins.MODEL_SLIM))
        for button in (self.model_classic, self.model_slim):
            button.setCheckable(True)
            button.setAutoExclusive(True)
            model_row.addWidget(button)
        model_row.addStretch(1)
        card.body.addLayout(model_row)

        self.skin_name = faint_label("")
        card.body.addWidget(self.skin_name)
        current = self.shell.settings.skin_model
        (self.model_slim if current == skins.MODEL_SLIM
         else self.model_classic).setChecked(True)
        return card

    def _editor_card(self) -> Card:
        card = Card()
        head = QHBoxLayout()
        head.addWidget(section_label("Textura"))
        head.addStretch(1)
        self.zoom_pill = Pill("PÍXEL A PÍXEL", dim=True)
        head.addWidget(self.zoom_pill)
        card.body.addLayout(head)
        card.body.addWidget(muted_label(
            "Clic izquierdo para pintar, clic derecho para borrar."))

        holder = QHBoxLayout()
        holder.addStretch(1)
        self.atlas = SkinAtlas()
        self.atlas.changed.connect(self._on_edited)
        holder.addWidget(self.atlas)
        holder.addStretch(1)
        card.body.addLayout(holder)

        tools = QHBoxLayout()
        tools.setSpacing(8)
        self.color_button = make_button(
            "Color", "ghost", "Elegir el color del pincel",
            self._pick_color)
        self._paint_swatch()
        self.brush_combo = QComboBox()
        for size in (1, 2, 3, 4):
            self.brush_combo.addItem(f"Pincel {size} px", size)
        self.brush_combo.currentIndexChanged.connect(
            lambda _index: self.atlas.set_brush(
                int(self.brush_combo.currentData() or 1)))
        self.brush_combo.setToolTip("Tamaño del pincel")
        self.eraser_button = make_button(
            "Borrar", "ghost", "Borrar píxeles (clic derecho)",
            self._toggle_eraser)
        self.eraser_button.setCheckable(True)
        self.undo_button = make_button(
            "Deshacer", "ghost", "Deshacer el último trazo",
            self.atlas.undo)
        self.redo_button = make_button(
            "Rehacer", "ghost", "Rehacer el trazo deshecho",
            self.atlas.redo)
        for widget in (self.color_button, self.brush_combo,
                       self.eraser_button):
            tools.addWidget(widget)
        tools.addStretch(1)
        card.body.addLayout(tools)

        history = QHBoxLayout()
        history.setSpacing(8)
        history.addStretch(1)
        history.addWidget(self.undo_button)
        history.addWidget(self.redo_button)
        card.body.addLayout(history)
        return card

    def _apply_card(self) -> Card:
        card = Card()
        head = QHBoxLayout()
        head.addWidget(section_label("Cuenta"))
        head.addStretch(1)
        self.account_pill = Pill("OFFLINE", dim=True)
        head.addWidget(self.account_pill)
        card.body.addLayout(head)

        self.account_hint = muted_label("")
        card.body.addWidget(self.account_hint)

        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(make_button(
            "Importar PNG…", "accent", "Cargar una skin desde el equipo",
            self._import))
        row.addWidget(make_button(
            "Guardar copia", "accent", "Guardar en la biblioteca local",
            self._save_copy))
        self.apply_button = make_button(
            "Aplicar a mi cuenta", "primary",
            "Subir la skin a Minecraft", self._apply)
        row.addWidget(self.apply_button)
        self.reset_button = make_button(
            "Restablecer", "danger", "Volver a la skin oficial",
            self._reset)
        row.addWidget(self.reset_button)
        card.body.addLayout(row)

        self.status_label = faint_label("")
        card.body.addWidget(self.status_label)
        return card

    def _library_card(self) -> Card:
        card = Card()
        head = QHBoxLayout()
        head.addWidget(section_label("Biblioteca"))
        head.addStretch(1)
        self.library_pill = Pill("0 SKINS", dim=True)
        head.addWidget(self.library_pill)
        card.body.addLayout(head)
        card.body.addWidget(muted_label(
            "Clic en una skin para editarla · «Al juego» la activa sin "
            "cuenta y sin conexión."))

        self.library = QListWidget()
        self.library.setMinimumHeight(110)
        self.library.setToolTip(
            "Clic en una fila para editarla; «Al juego» la activa sin cuenta")
        self.library.itemClicked.connect(self._on_library_clicked)
        card.body.addWidget(self.library)

        self.library_empty = QLabel("Todavía no hay skins guardadas.")
        self.library_empty.setObjectName("emptyState")
        self.library_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.library_empty.setMinimumHeight(110)
        self.library_empty.setVisible(False)
        card.body.addWidget(self.library_empty)
        return card

    def _offline_card(self) -> Card:
        card = Card()
        head = QHBoxLayout()
        head.addWidget(section_label("En el juego (sin conexión)"))
        head.addStretch(1)
        self.game_pill = Pill("NO ACTIVA", dim=True)
        head.addWidget(self.game_pill)
        card.body.addLayout(head)

        card.body.addWidget(muted_label(
            "Minecraft pinta la skin por defecto (Steve/Alex) cuando no hay "
            "sesión. Esto crea un resource pack local en .minecraft con tu "
            "skin y lo activa: se ve en partidas offline, sin internet y sin "
            "cuenta. Solo se añade el pack en options.txt (se guarda una "
            "copia options.txt.azero-bak); el resto de opciones no se toca."))

        row = QHBoxLayout()
        row.setSpacing(8)
        self.game_apply_button = make_button(
            "Usar en el juego", "primary",
            "Crear y activar el resource pack con la skin actual",
            self._apply_to_game)
        self.game_remove_button = make_button(
            "Quitar del juego", "ghost",
            "Desactivar el resource pack y borrar el archivo",
            self._remove_from_game)
        row.addWidget(self.game_apply_button)
        row.addWidget(self.game_remove_button)
        row.addStretch(1)
        card.body.addLayout(row)

        self.game_status = faint_label("")
        card.body.addWidget(self.game_status)
        card.body.addWidget(faint_label(
            "En servidores online, los demás jugadores ven la skin de tu "
            "cuenta; este pack cambia lo que ves en tu cliente."))
        return card

    # ------------------------------------------------------------ estado
    def refresh(self) -> None:
        name, _uuid, kind, online = self.shell._active_identity()
        self.account_pill.setText(kind)
        self.account_pill.set_dim(not online)
        if online:
            self.account_hint.setText(
                f"Se aplicará en la cuenta {name}.")
        else:
            self.account_hint.setText(
                "Sin sesión no se puede subir la skin a la cuenta; usa "
                "\u00aben el juego\u00bb para verla en partidas offline.")
        self._refresh_buttons()
        self._refresh_game_state()

    def _refresh_buttons(self) -> None:
        _name, _uuid, _kind, online = self.shell._active_identity()
        busy = self._worker is not None and self._worker.isRunning()
        self.undo_button.setEnabled(not busy)
        self.redo_button.setEnabled(not busy)
        self.apply_button.setEnabled(online and not busy)
        self.reset_button.setEnabled(online and not busy)

    def _load_initial(self) -> None:
        path = (self.shell.settings.skin_path or "").strip()
        loaded = False
        if path:
            try:
                data, size = skins.read_file(path)
                image = QImage.fromData(data, "PNG")
                if not image.isNull():
                    self._apply_image(image, size, path)
                    loaded = True
            except skins.SkinError:
                loaded = False
        if not loaded:
            self._apply_image(default_skin(), skins.SIZE_MODERN, "")
        self._refresh_library()
        self.refresh()

    def _apply_image(self, image: QImage, size: tuple[int, int],
                     path: str) -> None:
        if skins.is_legacy(size):
            image = expand_legacy(image)
        self._image = image.convertToFormat(QImage.Format.Format_ARGB32)
        self.size_pill.setText(f"{size[0]}x{size[1]}")
        self.atlas.set_image(self._image.copy())
        self.preview.set_skin(self._image,
                              self.shell.settings.skin_model
                              == skins.MODEL_SLIM)
        self.skin_name.setText(f"Archivo: {path}" if path
                               else "Skin inicial del launcher")
        self._path = path

    # ------------------------------------------------------------- editor
    def _on_edited(self) -> None:
        self._image = self.atlas.image().copy()
        self.preview.set_skin(
            self._image, self.shell.settings.skin_model
            == skins.MODEL_SLIM)
        self._dirty = True
        self._persist_timer.start()
        self._refresh_buttons()
        # Sin tocar el disco en cada píxel: solo se marca como pendiente.
        self._game_stale = True
        if self._game_enabled:
            self.game_pill.setText("ACTIVA · PENDIENTE")
            self.game_pill.set_dim(True)
            self.game_status.setText(
                "Pulsa «Usar en el juego» para actualizarla.")

    def _paint_swatch(self) -> None:
        color = self.atlas.color()
        self.color_button.setText(f"Color {color.name().upper()}")

    def _pick_color(self) -> None:
        chosen = QColorDialog.getColor(self.atlas.color(), self,
                                       "Color del pincel")
        if not chosen.isValid():
            return
        self.atlas.set_color(chosen)
        self.eraser_button.setChecked(False)
        self.atlas.set_erasing(False)
        self._paint_swatch()

    def _toggle_eraser(self, checked: bool = False) -> None:
        self.atlas.set_erasing(self.eraser_button.isChecked())

    def _set_model(self, model: str) -> None:
        self.shell.settings.skin_model = model
        try:
            self.shell.settings.save()
        except OSError:
            pass
        self.preview.set_skin(self._image, model == skins.MODEL_SLIM)

    # ----------------------------------------------------------- archivos
    def _import(self) -> None:
        chosen, _filter = QFileDialog.getOpenFileName(
            self, "Elegir skin", "", "Skin de Minecraft (*.png)")
        if not chosen:
            return
        try:
            data, size = skins.read_file(chosen)
        except skins.SkinError as error:
            QMessageBox.warning(self, "Skin no valida", str(error))
            return
        image = QImage.fromData(data, "PNG")
        if image.isNull():
            QMessageBox.warning(self, "Skin no valida",
                                "No se pudo leer la imagen PNG.")
            return
        self._name = chosen.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
        self._name = self._name.rsplit(".", 1)[0] or "Mi skin"
        self._apply_image(image, size, chosen)
        self._dirty = True
        self._persist_timer.start()
        self._set_status(f"Skin cargada ({size[0]}x{size[1]}).", "ok")

    def _save_copy(self) -> None:
        try:
            target = skins.save_to_library(png_bytes(self._image),
                                           self._name)
        except skins.SkinError as error:
            QMessageBox.warning(self, "No se pudo guardar", str(error))
            return
        self._refresh_library()
        self.shell.settings.skin_path = str(target)
        self._path = str(target)
        try:
            self.shell.settings.save()
        except OSError:
            pass
        self._set_status(f"Guardada en {target.name}.", "ok")

    # ------------------------------------------------------- juego offline
    def _refresh_game_state(self) -> None:
        try:
            enabled = skins.is_resource_pack_enabled()
        except skins.SkinError:
            enabled = False
        exists = skins.resource_pack_exists()
        self._game_enabled = enabled
        if enabled and exists:
            stale = self._game_stale
            self.game_pill.setText("ACTIVA · PENDIENTE" if stale
                                   else "ACTIVA")
            self.game_pill.set_dim(stale)
            self.game_status.setText(
                "Pulsa «Usar en el juego» para actualizarla." if stale
                else f"Pack activo: {skins.PACK_FILE_NAME}")
        elif exists:
            self.game_pill.setText("DESACTIVADA")
            self.game_pill.set_dim(True)
            self.game_status.setText(
                "El pack existe pero no está activo en el juego.")
        else:
            self.game_pill.setText("NO ACTIVA")
            self.game_pill.set_dim(True)
            self.game_status.setText(
                "Aún no hay pack: la skin se verá en el juego cuando la "
                "actives aquí.")
        self.game_remove_button.setEnabled(exists or enabled)

    def _apply_to_game(self) -> None:
        self.save_if_dirty()
        try:
            skins.write_resource_pack(png_bytes(self._image))
            skins.enable_resource_pack()
        except skins.SkinError as error:
            QMessageBox.warning(self, "No se pudo activar en el juego",
                                str(error))
            self._refresh_game_state()
            return
        self._game_stale = False
        self._refresh_game_state()
        self._set_status("Skin activa en el juego (sin conexión).", "ok")

    def _remove_from_game(self) -> None:
        try:
            skins.disable_resource_pack()
            (paths.MC_DIR / "resourcepacks"
             / skins.PACK_FILE_NAME).unlink(missing_ok=True)
        except (skins.SkinError, OSError) as error:
            QMessageBox.warning(self, "No se pudo quitar del juego",
                                str(error))
            return
        self._game_stale = False
        self._refresh_game_state()
        self._set_status("Resource pack desactivado.", "normal")

    def sync_game_pack(self) -> None:
        """Al jugar: si el pack está activo, lo actualiza con la skin actual."""
        try:
            if not skins.is_resource_pack_enabled():
                return
            skins.write_resource_pack(png_bytes(self._image))
        except skins.SkinError:
            return
        self._game_stale = False
        self._refresh_game_state()

    def _refresh_library(self) -> None:
        entries = skins.library_entries()
        self.library.clear()
        self.library.setVisible(bool(entries))
        self.library_empty.setVisible(not entries)
        if hasattr(self, "library_pill"):
            self.library_pill.setText(
                "1 SKIN" if len(entries) == 1 else f"{len(entries)} SKINS")
        current = (self.shell.settings.skin_path or "")
        for path in entries:
            row, layout = list_row()
            label = QLabel(path.stem)
            label.setObjectName("valueLabel")
            label.setToolTip(path.name)
            layout.addWidget(label, 1)
            if str(path) == current:
                layout.addWidget(Pill("EN USO", accent=True))
            # Dos acciones: el resto se hace pulsando la fila (editar).
            layout.addWidget(make_button(
                "Al juego", "accent",
                "Cargarla y verla en el juego, sin cuenta y sin conexión",
                lambda target=path: self._use_in_game(target)))
            layout.addWidget(make_button(
                "Eliminar", "danger", "Borrar de la biblioteca",
                lambda target=path: self._delete_from_library(target)))
            row.ensurePolished()
            row.setToolTip("Clic para editar esta skin")
            item = QListWidgetItem()
            item.setSizeHint(row.sizeHint())
            item.setData(Qt.ItemDataRole.UserRole, str(path))
            item.setToolTip(path.name)
            self.library.addItem(item)
            self.library.setItemWidget(item, row)

    def _on_library_clicked(self, item: QListWidgetItem) -> None:
        """Clic en la fila: carga esa skin en el editor y la vista previa."""
        target = item.data(Qt.ItemDataRole.UserRole)
        if target:
            self._load_from_library(Path(str(target)))

    def _load_from_library(self, path) -> None:
        try:
            data, size = skins.read_file(path)
        except skins.SkinError as error:
            QMessageBox.warning(self, "Skin no valida", str(error))
            return
        image = QImage.fromData(data, "PNG")
        if image.isNull():
            QMessageBox.warning(self, "Skin no valida",
                                "No se pudo leer la imagen PNG.")
            return
        self._name = path.stem
        self._apply_image(image, size, str(path))
        self.shell.settings.skin_path = str(path)
        try:
            self.shell.settings.save()
        except OSError:
            pass
        self._refresh_library()
        self._set_status(f"Cargada {path.name}.", "ok")

    def _use_in_game(self, path) -> None:
        """Carga una skin guardada y la deja activa en el juego."""
        self._load_from_library(path)
        self._apply_to_game()

    def _delete_from_library(self, path) -> None:
        answer = QMessageBox.question(
            self, "Eliminar skin",
            f"Se borrará '{path.name}' de la biblioteca local.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            skins.delete_from_library(path)
        except skins.SkinError as error:
            QMessageBox.warning(self, "No se pudo eliminar", str(error))
            return
        if str(path) == (self.shell.settings.skin_path or ""):
            self.shell.settings.skin_path = ""
        self._refresh_library()
        self._set_status(f"{path.name} eliminada.", "normal")

    def save_if_dirty(self) -> None:
        """Persiste la skin editada (al cambiar de pagina o cerrar)."""
        if not self._dirty:
            return
        self._dirty = False
        try:
            target = skins.library_dir() / "personal.png"
            target.write_bytes(png_bytes(self._image))
        except (OSError, skins.SkinError):
            return
        self.shell.settings.skin_path = str(target)
        self._path = str(target)
        try:
            self.shell.settings.save()
        except OSError:
            pass

    # -------------------------------------------------------------- cuenta
    def _apply(self) -> None:
        self.save_if_dirty()
        self._start_worker(png_bytes(self._image))

    def _reset(self) -> None:
        answer = QMessageBox.question(
            self, "Restablecer skin",
            "Se aplicará la skin por defecto de Minecraft en tu cuenta.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._start_worker(None)

    def _start_worker(self, data: bytes | None) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        worker = SkinWorker(self.shell.settings, data,
                            self.shell.settings.skin_model, self)
        worker.done.connect(self._on_worker_done)
        worker.failed.connect(self._on_worker_failed)
        worker.finished.connect(self._on_worker_finished)
        self._worker = worker
        self._set_status("Contactando con Minecraft Services…", "normal")
        self._refresh_buttons()
        worker.start()

    def _on_worker_done(self, message: str) -> None:
        self._set_status(message, "ok")

    def _on_worker_failed(self, message: str) -> None:
        self._set_status("No se pudo aplicar la skin.", "error")
        QMessageBox.warning(self, "Skin no aplicada", message)

    def _on_worker_finished(self) -> None:
        worker = self._worker
        self._worker = None
        if worker is not None:
            worker.deleteLater()
        self._refresh_buttons()

    def shutdown(self) -> None:
        worker = self._worker
        if worker is not None and worker.isRunning():
            worker.wait(1500)
        self.save_if_dirty()

    def _set_status(self, text: str, kind: str = "normal") -> None:
        self.status_label.setText(text)
        name = {"ok": "statusOk", "error": "statusError"}.get(
            kind, "faint")
        self.status_label.setObjectName(name)
        repolish(self.status_label)
        self.shell._set_status(text, kind)
