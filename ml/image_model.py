"""
Image classifier: MobileNetV2 transfer learning (TensorFlow/Keras).

MobileNetV2 is a small, well-known CNN pre-trained on ImageNet. We reuse its
learned filters (transfer learning), put a small trainable "head" on top for
our 6 classes, and optionally fine-tune the last layers.

This module only BUILDS the model; train_image_model.py drives the training.
TensorFlow is a heavy dependency, so it is imported lazily by the training
script - the web app runs fine without it (demo mode).
"""

IMG_SIZE = (224, 224)   # MobileNetV2 input size
BATCH_SIZE = 16   # small batch keeps memory low (student laptops)
SEED = 42


def build_datasets(data_dir, validation_split=0.2):
    """Load data/images/<class_name>/... into train + validation datasets."""
    import tensorflow as tf

    train_ds, val_ds = tf.keras.utils.image_dataset_from_directory(
        data_dir,
        validation_split=validation_split,
        subset="both",
        seed=SEED,
        image_size=IMG_SIZE,
        batch_size=BATCH_SIZE,
        label_mode="int",
    )
    class_names = train_ds.class_names

    # MobileNetV2 expects inputs scaled to [-1, 1].
    preprocess = tf.keras.applications.mobilenet_v2.preprocess_input
    autotune = tf.data.AUTOTUNE
    train_ds = train_ds.map(lambda x, y: (preprocess(x), y),
                            num_parallel_calls=autotune).cache().prefetch(autotune)
    val_ds = val_ds.map(lambda x, y: (preprocess(x), y),
                        num_parallel_calls=autotune).cache().prefetch(autotune)
    return train_ds, val_ds, class_names


def build_model(num_classes):
    """MobileNetV2 base (frozen) + augmentation + small trainable head."""
    import tensorflow as tf

    # Data augmentation layers - only active during training.
    augmentation = tf.keras.Sequential([
        tf.keras.layers.RandomFlip("horizontal"),
        tf.keras.layers.RandomRotation(0.10),
        tf.keras.layers.RandomZoom(0.10),
    ], name="augmentation")

    base = tf.keras.applications.MobileNetV2(
        input_shape=IMG_SIZE + (3,),
        include_top=False,          # drop the ImageNet 1000-class head
        weights="imagenet",
    )
    base.trainable = False          # stage 1: train the new head only

    inputs = tf.keras.Input(shape=IMG_SIZE + (3,))
    x = augmentation(inputs)
    x = base(x, training=False)
    x = tf.keras.layers.GlobalAveragePooling2D()(x)
    x = tf.keras.layers.Dropout(0.3)(x)
    outputs = tf.keras.layers.Dense(num_classes, activation="softmax")(x)

    model = tf.keras.Model(inputs, outputs)
    model.compile(
        optimizer=tf.keras.optimizers.Adam(1e-3),
        loss="sparse_categorical_crossentropy",
        metrics=["accuracy"],
    )
    return model, base


def fine_tune(model, base, train_ds, val_ds, unfreeze_last=40, epochs=10):
    """Stage 2: unfreeze the last layers of the base and train slowly."""
    import tensorflow as tf

    base.trainable = True
    for layer in base.layers[:-unfreeze_last]:
        layer.trainable = False
    model.compile(
        optimizer=tf.keras.optimizers.Adam(1e-5),   # 100x smaller learning rate
        loss="sparse_categorical_crossentropy",
        metrics=["accuracy"],
    )
    callbacks = [
        tf.keras.callbacks.EarlyStopping(
            monitor="val_loss", patience=3, restore_best_weights=True),
    ]
    return model.fit(train_ds, validation_data=val_ds,
                     epochs=epochs, callbacks=callbacks)
