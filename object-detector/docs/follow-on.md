# Follow-on work

Ideas left out of the auto-labelling work of December 2026, and what would make
each worth doing. Measure first: `object-detector-ml benchmark` (README, *Measure*).

## The models, compared

On 160 of project 10's aquarium photos (December 2026). Thresholds were chosen on
half of them and scored on the other half; F1 is over every box.

| Boxes for a class name | OWLv2 | SAM 3 |
|---|---|---|
| F1, best single threshold | 0.596 (0.42) | 0.660 (0.69) |
| F1, a threshold for each class | 0.594 | 0.664 |
| mAP50 | 0.508 | 0.568 |
| Seconds a photo | 0.15 | 0.38 |
| GPU memory | 0.9 GB | 2.3 GB |

SAM 3 is the default. It gained most on jellyfish (F1 0.54 to 0.73) and lost on
sharks (0.49 to 0.31: it finds 20% of them, OWLv2 37%). Try a fuller description of a
class it misses, or set `OBJECT_DETECTOR_FINDER=owlv2`.

| Likeness of pictures | DINOv2 | DINOv3 |
|---|---|---|
| An object's 10 nearest that are of its class | 82.1% | 82.1% |
| Classes shared by photos that look alike | 0.723 | 0.718 |
| GPU memory | 1.2 GB | 1.1 GB |

These are level; DINOv3 is the default as the newer model, not for a measured gain.

One dataset, and some classes had under 20 boxes to score: measure again on photos
of another kind before relying on this for them.

Overlap rules moved F1 by about 0.01, so a better model or better
descriptions are where the gain is. For scale, RF-DETR nano trained for 10 epochs on
142 of these photos reached mAP50 0.85, though on only 14 test photos: train early,
and let the champion suggest the rest.

Also unmeasured: whether **Choose what to label next** gets to a good model with
fewer labels than folder order does.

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

- **Why it waits:** only short test runs have been made on real photos, so there is
  no settled model to improve on, and each new setting makes tuning's search larger.
- **Worth doing when:** the per-class table shows training scores well above test
  scores (add augmentation), or small objects doing worst (raise the resolution).

## Look harder for what the labels name, by default

`OBJECT_DETECTOR_CLUE_SHARE` stays at 1 (off): measured on 31 December 2026 on an
aquarium project of 160 photos, it did not help.

| Finder | Share chosen | F1 without | F1 with right labels | F1 with spoiled labels |
|---|---|---|---|---|
| SAM 3 | 1.0 (off) | 0.649 | 0.649 | 0.649 |
| OWLv2 | 0.8 | 0.582 | 0.585 | 0.584 |

A second check with SAM 3 on all 160 photos, with no half held back: of 229 labelled
classes, 51 got no suggestion of their class. Lower shares found few of those and added
more wrong boxes than right ones (at 0.5: 6 right, 18 wrong, 27 still nothing). A wrong
label added to each photo brought a false box on 4 of them at 0.7 and 10 at 0.5.

- **Why it waits:** there is no share at which it pays off.
- **Worth doing when:** the finder changes, or a project's labels name things it misses
  far more often. **Measure** there, and make the share the default only if it helps
  with spoiled labels on the half it didn't choose on.

## Boxes from COCO or YOLO files that are already there

A new project of a folder that has them would start with those boxes.

- **Why it waits:** the app refuses such a folder's formats now, so nothing is lost, and
  it can only read the layout it writes. Others' differ in names and class numbers.
- **Worth doing when:** there is a dataset to bring in. `src/annotation_reader.py` reads
  both formats already.

## Several projects for one folder

- **Why it waits:** two would write different boxes to the same files. Modes cover
  working through part of a folder.
- **Worth doing when:** one folder needs two sets of classes. Each project would then
  need a folder of its own for its files.

## Search one photo again while you wait

After adding a label, look for it on that photo at once, without a run.

- **Why it waits:** the models are loaded for a job and the GPU is lent for one, so a
  single photo would take most of a minute.
- **Worth doing when:** the finder can stay loaded, or runs fast enough on the CPU.
