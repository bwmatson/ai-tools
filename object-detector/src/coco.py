from src.models import ImageRecord


def document(classes: list[str], images: list[tuple[ImageRecord, str]]) -> dict:
    """COCO detection JSON for these images, each with the file name to give it."""
    category = {name: number for number, name in enumerate(classes, start=1)}
    annotations = []
    for image, _ in images:
        for box in image.boxes:
            annotations.append(
                {
                    "id": len(annotations) + 1,
                    "image_id": image.id,
                    "category_id": category[box.class_name],
                    "bbox": [box.x, box.y, box.width, box.height],
                    "area": box.width * box.height,
                    "iscrowd": 0,
                }
            )
    return {
        "images": [
            {"id": i.id, "file_name": name, "width": i.width, "height": i.height}
            for i, name in images
        ],
        "annotations": annotations,
        "categories": [{"id": number, "name": name} for name, number in category.items()],
    }


def export(classes: list[str], images: list[ImageRecord]) -> dict:
    """The annotations alone: `file_name` is the path under the images root."""
    return document(classes, [(i, i.path) for i in images])
