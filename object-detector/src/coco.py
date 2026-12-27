from src.models import ImageRecord


def export(classes: list[str], images: list[ImageRecord]) -> dict:
    """COCO detection JSON. `file_name` is the path under the images root."""
    category = {name: number for number, name in enumerate(classes, start=1)}
    annotations = []
    for image in images:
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
            {"id": i.id, "file_name": i.path, "width": i.width, "height": i.height} for i in images
        ],
        "annotations": annotations,
        "categories": [{"id": number, "name": name} for name, number in category.items()],
    }
