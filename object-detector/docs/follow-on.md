# Follow-on work

Ideas left out of the auto-labelling work of December 2026, and what would make
each worth doing. Measure first: `object-detector-ml benchmark` (README, *Measure*).

## Accept confident boxes automatically

Boxes above a high confidence would be accepted without a person looking.

- **Why it waits:** a wrong box accepted unseen is trained on, and the next model
  then agrees with it. Nobody has measured how often that would happen here.
- **Worth doing when:** on held-out photos, a class has a threshold with at least
  98% precision that still covers a third of its boxes. Start with those classes
  only, mark the boxes as machine-accepted, and check a random sample.

## Example boxes from other photos as prompts

Show the finder a few boxed examples instead of, or as well as, the class name.

- **Why it waits:** SAM 3 takes example boxes, but its documentation only shows
  them on the photo being searched. Matching OWLv2's regions to boxed examples
  with DINOv2 was tried here and couldn't tell right regions from wrong ones on
  real photos (`src/ml/by_name.py`).
- **Worth doing when:** a class can't be described in words well enough to be
  found, and the champion is still too weak to suggest it.

## Check labels with models that never saw them

Train k models, each on all but one part of the labels, and check every label with
the model that didn't learn from it.

- **Why it waits:** it costs k training runs. The champion's check is free, but it
  learnt from most of the labels it checks, so it misses some mistakes.
- **Worth doing when:** findings on the validation and test photos, which the
  champion never trained on, are clearly more frequent than on training photos.

## More augmentation and training settings

Open up RF-DETR's augmentation, early stopping and resolution to people and tuning.

- **Why it waits:** no model has been trained on a real project yet, so there is
  nothing to improve on, and each new setting makes tuning's search larger.
- **Worth doing when:** the per-class table shows training scores well above test
  scores (add augmentation), or small objects doing worst (raise the resolution).
