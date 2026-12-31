"""Where a model disagrees with what a person labelled. Plain Python, so it tests
without a GPU."""

from src.models import Box, Finding, FindingKind

# How sure the model must be, whatever threshold suggestions use: a finding asks a
# person to look again at a photo they had finished.
SURE = 0.6
# This much overlap makes two boxes one thing; this little makes them two. Between
# them the thing is boxed, only loosely, which is not a missing label.
SAME = 0.5
APART = 0.3


def doubts(
    labelled: list[Box], predicted: list[tuple[Box, float]], thresholds: dict[str, float]
) -> list[Finding]:
    """Things the model is sure of that have no box, or one of another class."""
    sure = sorted(
        (
            (box, score)
            for box, score in predicted
            if score >= max(thresholds.get(box.class_name, 1), SURE)
        ),
        key=lambda found: -found[1],
    )
    # Boxes the model agrees with; a second opinion on the same place is not a doubt.
    agreed = [
        box
        for box in labelled
        if any(p.class_name == box.class_name and p.overlap(box) >= SAME for p, _ in sure)
    ]
    found: list[Finding] = []
    for box, score in sure:
        if any(box.overlap(other) >= SAME for other in [*agreed, *found]):
            continue
        most = max((box.overlap(other) for other in labelled), default=0)
        if APART <= most < SAME:
            continue
        kind = FindingKind.WRONG_CLASS if most >= SAME else FindingKind.MISSING
        place = box.model_dump(include={"class_name", "x", "y", "width", "height"})
        found.append(Finding(kind=kind, score=score, **place))
    return found


def unlabelled(
    labelled: list[Box],
    predicted: list[tuple[Box, float]],
    wanted: list[str],
    thresholds: dict[str, float],
) -> list[Finding]:
    """For each class in `wanted`, which the photo's labels name and nothing is boxed
    as, the surest place for it, from its threshold up."""
    found = []
    for name in wanted:
        for box, score in sorted(predicted, key=lambda p: -p[1]):
            if box.class_name != name:
                continue
            if score < thresholds.get(name, 2):
                break
            most = max((box.overlap(other) for other in labelled), default=0)
            if APART <= most < SAME:
                continue
            kind = FindingKind.WRONG_CLASS if most >= SAME else FindingKind.MISSING
            place = box.model_dump(include={"class_name", "x", "y", "width", "height"})
            found.append(Finding(kind=kind, score=score, **place))
            break
    return found
