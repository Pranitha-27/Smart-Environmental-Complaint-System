# Free datasets for the image classifier

The text model trains on the **synthetic** dataset created by
`scripts/generate_text_data.py` (no download needed). The **image** model needs
real photos, organised as:

```
data/images/
├── Waste Dumping/       ← photos of garbage dumps, overflowing bins, debris
├── Water Pollution/     ← polluted/foamy lakes, contaminated water, dead fish
├── Air Pollution/       ← smoke, smog, dust, chimneys, burning waste
├── Noise Pollution/     ← loudspeakers, traffic, construction machinery
├── Sewage Overflow/     ← overflowing drains/manholes, stagnant sewage
└── Irrelevant/          ← selfies, food, random objects, screenshots (spam)
```

**Recommended size:** at least 150–300 images per class. More is better.

## Where to get free, legal images

| Class | Free source | Notes |
|---|---|---|
| Waste Dumping | [TACO dataset](http://tacodataset.org/) (trash in the wild, CC-BY), [TrashNet](https://github.com/garythung/trashnet) (GitHub), Kaggle "Garbage Classification" | Kaggle needs a free account; check each dataset's license page |
| Water Pollution | Kaggle "Water Pollution" / "Polluted Lake" image collections; Wikimedia Commons category *Water pollution* (CC licenses) | filter by license "CC BY / CC0" |
| Air Pollution | Wikimedia Commons category *Air pollution*, Kaggle "Smog / Haze images" | |
| Noise Pollution | Wikimedia Commons (loudspeakers, traffic, construction), ImageNet "loudspeaker" synsets | noise is hard to show in a photo — pictures of the *source* are what we train on |
| Sewage Overflow | Wikimedia Commons *Sewage* categories, Kaggle "Drain / Sewer" sets | |
| Irrelevant | Any free photo collection not related to the classes above: food, pets, selfies, buildings (e.g. [CIFAR-10](https://www.cs.toronto.edu/~kriz/cifar.html) images, Flickr CC0) | aim for the same count as the smallest real class |

Rules for a college project:

1. **Only free licenses** (CC0 / CC-BY / public domain) — record the source of
   every batch in a `data/images/SOURCES.txt` file.
2. Rename files to `<class>_<source>_<number>.jpg` (e.g. `waste_taco_001.jpg`).
3. Keep the folder names **exactly** as above — the training script uses them
   as class labels.
4. Aim for balanced classes; if one class has fewer images, either collect more
   or remove excess images from the other classes.

## Then train

```bash
# uncomment tensorflow in requirements.txt first, then:
pip install tensorflow
python train_image_model.py
```

The script prints the measured validation accuracy and saves
`models/image_model.keras` + `models/image_labels.json`. Until that file
exists, the web app runs in clearly-labelled **demo mode** (text model +
keyword rules only).
