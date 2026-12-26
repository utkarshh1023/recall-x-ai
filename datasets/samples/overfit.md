# Overfitting and regularization

A model overfits when training loss keeps falling while validation loss rises. Remedies include more data, early stopping, dropout, weight decay and simpler models. Cross-validation gives a steadier estimate than one split when data is scarce. Leakage is a common hidden cause of suspiciously good scores: fit the scaler on the training fold only.
