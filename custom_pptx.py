"""Name-addressable shape registry overlay for python-pptx."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any, Callable, Iterator

from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.oxml.ns import qn
from pptx.shapes.base import BaseShape
from pptx.slide import Slide
from pptx.util import Emu, Length, Pt

Transform = tuple[float, float, float, float]
IDENTITY_TRANSFORM: Transform = (1.0, 1.0, 0.0, 0.0)


def get_object_name(shape: BaseShape) -> str:
    """Return a shape's cNvPr name."""
    return shape.name


def set_object_name(shape: BaseShape, name: str) -> None:
    """Set a shape's cNvPr name."""
    shape.name = name


def get_element(shape: BaseShape) -> Any:
    """Return the shape's underlying lxml element for raw XML access."""
    return shape._element


def _get_cnvpr(shape: BaseShape) -> Any:
    """Return the shape's p:cNvPr element, regardless of shape type."""
    return shape._element._nvXxPr.cNvPr


def get_hidden(shape: BaseShape) -> bool:
    """Return whether a shape (or group) is marked hidden."""
    return _get_cnvpr(shape).get("hidden") == "1"


def set_hidden(shape: BaseShape, value: bool) -> None:
    """Mark a shape (or group) as hidden or visible."""
    cNvPr = _get_cnvpr(shape)
    if value:
        cNvPr.set("hidden", "1")
    elif "hidden" in cNvPr.attrib:
        del cNvPr.attrib["hidden"]


METADATA_EXT_URI = "PptxRegistryMetadata"


def _find_metadata_element(shape: BaseShape) -> Any:
    """Return the custom metadata element inside cNvPr's extLst, or None if absent."""
    ext_lst = _get_cnvpr(shape).find(qn("a:extLst"))
    if ext_lst is None:
        return None

    for ext in ext_lst.findall(qn("a:ext")):
        if ext.get("uri") == METADATA_EXT_URI:
            return ext.find("registryMeta")

    return None


def _get_or_create_metadata_element(shape: BaseShape) -> Any:
    """Return the custom metadata element inside cNvPr's extLst, creating it if absent."""
    existing = _find_metadata_element(shape)
    if existing is not None:
        return existing

    cNvPr = _get_cnvpr(shape)
    ext_lst = cNvPr.find(qn("a:extLst"))
    if ext_lst is None:
        ext_lst = etree.SubElement(cNvPr, qn("a:extLst"))

    ext = etree.SubElement(ext_lst, qn("a:ext"))
    ext.set("uri", METADATA_EXT_URI)
    return etree.SubElement(ext, "registryMeta")


def get_metadata(shape: BaseShape, key: str | None = None) -> dict[str, str] | str | None:
    """Return all custom metadata on a shape as a dict, or a single value if key is given."""
    element = _find_metadata_element(shape)
    metadata = dict(element.attrib) if element is not None else {}
    return metadata if key is None else metadata.get(key)


def set_metadata(shape: BaseShape, key: str, value: str) -> None:
    """Set a single custom metadata key on a shape."""
    _get_or_create_metadata_element(shape).set(key, value)


def delete_metadata(shape: BaseShape, key: str | None = None) -> None:
    """Delete a single metadata key, or all metadata on the shape if key is None."""
    element = _find_metadata_element(shape)
    if element is None:
        return

    if key is None:
        ext = element.getparent()
        ext.getparent().remove(ext)
    elif key in element.attrib:
        del element.attrib[key]


def _child_transform(group: BaseShape, transform: Transform) -> Transform:
    """Compose a group's own transform with its parent's, mapping child space to slide-absolute space."""
    scale_x, scale_y, offset_x, offset_y = transform
    element = group._element
    ch_off_x, ch_off_y = element.chOff.x, element.chOff.y
    ch_ext_cx, ch_ext_cy = element.chExt.cx, element.chExt.cy

    new_scale_x = scale_x * group.width / ch_ext_cx
    new_scale_y = scale_y * group.height / ch_ext_cy
    new_offset_x = offset_x + scale_x * group.left - new_scale_x * ch_off_x
    new_offset_y = offset_y + scale_y * group.top - new_scale_y * ch_off_y

    return new_scale_x, new_scale_y, new_offset_x, new_offset_y


def _absolute_bbox(shape: BaseShape, transform: Transform) -> tuple[int, int, int, int]:
    """Convert a shape's local left/top/width/height to absolute slide coordinates."""
    scale_x, scale_y, offset_x, offset_y = transform
    left = round(offset_x + scale_x * shape.left)
    top = round(offset_y + scale_y * shape.top)
    width = round(scale_x * shape.width)
    height = round(scale_y * shape.height)
    return left, top, width, height


def _walk(
    shapes: Any, group_name: str | None = None, transform: Transform = IDENTITY_TRANSFORM
) -> Iterator[tuple[BaseShape, str | None, Any, Transform]]:
    """Yield (shape, enclosing_group_name, owning_shapes_collection, transform) recursively."""
    for shape in shapes:
        yield shape, group_name, shapes, transform
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from _walk(shape.shapes, shape.name, _child_transform(shape, transform))


def _find(slide: Slide, ref: int | str) -> tuple[BaseShape | None, Any, Transform | None]:
    """Return (shape, owning_shapes_collection, transform) for ref, an object name or a list_shapes index."""
    for index, (shape, _, container, transform) in enumerate(_walk(slide.shapes)):
        match = shape.name == ref if isinstance(ref, str) else index == ref
        if match:
            return shape, container, transform

    return None, None, None


def list_shapes(slide: Slide) -> list[dict[str, Any]]:
    """List every shape on a slide, recursing into groups, with absolute position and key properties."""
    shapes = []

    for index, (shape, group_name, _, transform) in enumerate(_walk(slide.shapes)):
        left, top, width, height = _absolute_bbox(shape, transform)
        info = {
            "index": index,
            "name": shape.name,
            "group_name": group_name,
            "shape_type": shape.shape_type,
            "left": left,
            "top": top,
            "width": width,
            "height": height,
            "hidden": get_hidden(shape),
            "metadata": get_metadata(shape),
            "has_text_frame": shape.has_text_frame,
        }
        if shape.has_text_frame:
            info["text"] = shape.text_frame.text
        shapes.append(info)

    return shapes


def list_groups(slide: Slide) -> dict[str, list[str]]:
    """Return each group's name mapped to the names of its direct child shapes."""
    groups = {}

    for shape, _, _, _ in _walk(slide.shapes):
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            groups[shape.name] = [child.name for child in shape.shapes]

    return groups


def _format_shape_label(name: str, group_name: str | None, hidden: bool) -> str:
    label = name if group_name is None else f"{group_name}/{name}"
    return f"{label} (hidden)" if hidden else label


def debug_print(slide: Slide) -> None:
    """Print each shape's index and object name, qualified by group name and hidden status."""
    for info in list_shapes(slide):
        label = _format_shape_label(info["name"], info["group_name"], info["hidden"])
        print(f"{info['index']} - {label}")


DEBUG_LABEL_PREFIX = "__debug_label__"


def add_debug_labels(slide: Slide) -> None:
    """Add a visible label with each shape's index, object name, and hidden status, for visual debugging."""
    targets = [(shape, group_name, transform) for shape, group_name, _, transform in _walk(slide.shapes)]

    for index, (shape, group_name, transform) in enumerate(targets):
        if shape.name.startswith(DEBUG_LABEL_PREFIX):
            continue
        left, top, _, _ = _absolute_bbox(shape, transform)
        label = _format_shape_label(shape.name, group_name, get_hidden(shape))
        _add_debug_label(slide, f"{index} - {label}", left, top)


def clear_debug_labels(slide: Slide) -> None:
    """Remove every label added by add_debug_labels."""
    for shape in list(slide.shapes):
        if shape.name.startswith(DEBUG_LABEL_PREFIX):
            shape._element.getparent().remove(shape._element)


def _add_debug_label(slide: Slide, text: str, left: Length, top: Length) -> BaseShape:
    label = slide.shapes.add_textbox(left, top, Emu(1600000), Emu(230000))
    label.name = f"{DEBUG_LABEL_PREFIX}{text}"

    text_frame = label.text_frame
    text_frame.word_wrap = False
    text_frame.margin_left = text_frame.margin_right = 0
    text_frame.margin_top = text_frame.margin_bottom = 0
    run = text_frame.paragraphs[0].add_run()
    run.text = text
    run.font.size = Pt(10)
    run.font.bold = True
    run.font.color.rgb = RGBColor(0xFF, 0x00, 0x00)

    label.fill.solid()
    label.fill.fore_color.rgb = RGBColor(0xFF, 0xFF, 0x00)
    label.line.color.rgb = RGBColor(0x00, 0x00, 0x00)
    label.line.width = Pt(0.5)
    return label


def get_shape(slide: Slide, ref: int | str) -> BaseShape | None:
    """Return the shape matching the given object name or list_shapes index, searching into groups too."""
    shape, _, _ = _find(slide, ref)
    return shape


def delete_shape(slide: Slide, ref: int | str) -> None:
    """Delete the shape matching the given object name or list_shapes index, searching into groups too."""
    shape, _, _ = _find(slide, ref)
    if shape is None:
        print(f"Warning: no shape matching '{ref}' on this slide, skipping delete")
        return

    shape._element.getparent().remove(shape._element)


def replace_with_image(slide: Slide, ref: int | str, image_path: str) -> BaseShape | None:
    """Replace a shape (by object name or list_shapes index) with a picture at the same position and size."""
    shape, container, _ = _find(slide, ref)
    if shape is None:
        print(f"Warning: no shape matching '{ref}' on this slide, skipping replace")
        return None

    name = shape.name
    left, top, width, height = shape.left, shape.top, shape.width, shape.height
    shape._element.getparent().remove(shape._element)

    picture = container.add_picture(image_path, left, top, width, height)
    picture.name = name
    return picture


def _to_rgb(value: RGBColor | str) -> RGBColor:
    return value if isinstance(value, RGBColor) else RGBColor.from_string(value)


def _each_run(shape: BaseShape):
    for paragraph in shape.text_frame.paragraphs:
        yield from paragraph.runs


def _set_text(shape: BaseShape, value: str) -> None:
    if not shape.has_text_frame:
        print(f"Warning: shape '{shape.name}' has no text frame, skipping 'text'")
        return
    shape.text_frame.text = value


def _set_left(shape: BaseShape, value: Length, transform: Transform) -> None:
    scale_x, _, offset_x, _ = transform
    shape.left = Emu(round((value - offset_x) / scale_x))


def _set_top(shape: BaseShape, value: Length, transform: Transform) -> None:
    _, scale_y, _, offset_y = transform
    shape.top = Emu(round((value - offset_y) / scale_y))


def _set_width(shape: BaseShape, value: Length, transform: Transform) -> None:
    scale_x, _, _, _ = transform
    shape.width = Emu(round(value / scale_x))


def _set_height(shape: BaseShape, value: Length, transform: Transform) -> None:
    _, scale_y, _, _ = transform
    shape.height = Emu(round(value / scale_y))


def _set_fill_color(shape: BaseShape, value: RGBColor | str) -> None:
    shape.fill.solid()
    shape.fill.fore_color.rgb = _to_rgb(value)


def _set_line_color(shape: BaseShape, value: RGBColor | str) -> None:
    shape.line.color.rgb = _to_rgb(value)


def _set_line_width(shape: BaseShape, value: Length) -> None:
    shape.line.width = value


def _set_font_size(shape: BaseShape, value: Length) -> None:
    for run in _each_run(shape):
        run.font.size = value


def _set_font_bold(shape: BaseShape, value: bool) -> None:
    for run in _each_run(shape):
        run.font.bold = value


def _set_font_color(shape: BaseShape, value: RGBColor | str) -> None:
    rgb = _to_rgb(value)
    for run in _each_run(shape):
        run.font.color.rgb = rgb


def _set_metadata_prop(shape: BaseShape, value: dict[str, str]) -> None:
    for key, item_value in value.items():
        set_metadata(shape, key, item_value)


POSITION_PROPS = {"left", "top", "width", "height"}

PROPERTY_SETTERS: dict[str, Callable[..., None]] = {
    "name": set_object_name,
    "text": _set_text,
    "left": _set_left,
    "top": _set_top,
    "width": _set_width,
    "height": _set_height,
    "fill_color": _set_fill_color,
    "line_color": _set_line_color,
    "line_width": _set_line_width,
    "font_size": _set_font_size,
    "font_bold": _set_font_bold,
    "font_color": _set_font_color,
    "hidden": set_hidden,
    "metadata": _set_metadata_prop,
}


def update_shape(
    slide: Slide,
    object_name: int | str,
    *,
    xml_transform: Callable[[Any], None] | None = None,
    **props: Any,
) -> BaseShape | None:
    """Update a shape's properties by object name or list_shapes index, warning on unknown property keys."""
    shape, _, transform = _find(slide, object_name)
    if shape is None:
        print(f"Warning: no shape matching '{object_name}' on this slide, skipping update")
        return None

    for prop_name, value in props.items():
        setter = PROPERTY_SETTERS.get(prop_name)
        if setter is None:
            print(f"Warning: unknown property '{prop_name}', skipping")
            continue
        if prop_name in POSITION_PROPS:
            setter(shape, value, transform)
        else:
            setter(shape, value)

    if xml_transform is not None:
        xml_transform(shape._element)

    return shape


class PptxRegistry:
    """Context-managed open/save/close wrapper around a python-pptx Presentation."""

    def __init__(self, path: str) -> None:
        self.path = path
        self.presentation: Presentation | None = None
        self.open()

    def __enter__(self) -> PptxRegistry:
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def open(self) -> Presentation:
        self.presentation = Presentation(self.path)
        return self.presentation

    def save(self, path: str | None = None) -> None:
        self.presentation.save(path or self.path)

    def close(self) -> None:
        self.presentation = None

    def slide(self, slide_ref: int | str) -> Slide | None:
        """Return a slide by positional index or by slide name."""
        index = _resolve_slide_index(self.presentation, slide_ref)
        if index is None:
            print(f"Warning: no slide named '{slide_ref}'")
            return None
        return self.presentation.slides[index]

    def save_slide_image(self, slide_ref: int | str, output_path: str = "output.png") -> str | None:
        """Save a slide (by index or name) as a PNG or JPEG image, format inferred from output_path's extension.

        Windows only. Requires PowerPoint installed and the pywin32 package (pip install pywin32).
        """
        index = _resolve_slide_index(self.presentation, slide_ref)
        if index is None:
            print(f"Warning: no slide named '{slide_ref}', skipping image export")
            return None

        import win32com.client

        image_format = "JPG" if Path(output_path).suffix.lower() in (".jpg", ".jpeg") else "PNG"

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_pptx = str(Path(tmp_dir) / "render.pptx")
            self.presentation.save(tmp_pptx)

            powerpoint = win32com.client.Dispatch("PowerPoint.Application")
            powerpoint.DisplayAlerts = 0
            com_presentation = powerpoint.Presentations.Open(tmp_pptx, WithWindow=False)
            try:
                com_presentation.Slides(index + 1).Export(str(Path(output_path).resolve()), image_format)
            finally:
                com_presentation.Close()
                powerpoint.Quit()

        return output_path


def _resolve_slide_index(presentation: Presentation, slide_ref: int | str) -> int | None:
    """Return the positional index for slide_ref, resolving a slide name to its index."""
    if not isinstance(slide_ref, str):
        return slide_ref

    for index, slide in enumerate(presentation.slides):
        if slide.name == slide_ref:
            return index

    return None



if __name__ == "__main__":
    from pptx.util import Emu, Inches, Pt

    demo_path = "demo.pptx"

    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.name = "cover"
    slide.shapes.add_shape(1, Emu(914400), Emu(914400), Emu(2743200), Emu(1828800))
    prs.save(demo_path)

    with PptxRegistry(demo_path) as registry:
        demo_slide = registry.slide("cover")

        first_shape = get_shape(demo_slide, list_shapes(demo_slide)[0]["name"])
        set_object_name(first_shape, "hero_rect")
        print("object_name:", get_object_name(first_shape))

        update_shape(
            demo_slide,
            "hero_rect",
            fill_color="2E86AB",
            line_color="1B4965",
            line_width=Pt(2),
            text="Hello, registry",
        )

        print("\n--- debug_print after styling ---")
        debug_print(demo_slide)

        update_shape(demo_slide, "hero_rect", hidden=True)
        print("\nhidden:", get_hidden(get_shape(demo_slide, "hero_rect")))

        update_shape(demo_slide, "hero_rect", hidden=False)
        print("hidden:", get_hidden(get_shape(demo_slide, "hero_rect")))

        print("\n--- grouping ---")
        label_a = demo_slide.shapes.add_textbox(Inches(4), Inches(1), Inches(1), Inches(1))
        label_a.name = "label_a"
        label_b = demo_slide.shapes.add_textbox(Inches(5), Inches(1), Inches(1), Inches(1))
        label_b.name = "label_b"
        group = demo_slide.shapes.add_group_shape([label_a, label_b])
        set_object_name(group, "label_group")

        print("list_groups:", list_groups(demo_slide))
        print("debug_print with group nesting:")
        debug_print(demo_slide)

        update_shape(demo_slide, "label_group", hidden=True)
        print("\nlabel_group hidden:", get_hidden(get_shape(demo_slide, "label_group")))

        print("\n--- visual debug labels ---")
        add_debug_labels(demo_slide)
        registry.save("debug.pptx")
        print("saved debug.pptx (open in PowerPoint to see labeled shapes)")

        try:
            registry.save_slide_image(0, "debug.png")
            print("saved debug.png")
        except (ImportError, OSError) as error:
            print(f"save_slide_image unavailable in this environment: {error}")

        clear_debug_labels(demo_slide)

        registry.save()