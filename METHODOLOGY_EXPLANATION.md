# Explanation of Methodology Diagrams

## Fig. 1: Block Diagram of the Methodology (main diagram)

Fig. 1 shows the overall methodology of the proposed system in the form of a
block diagram. The methodology consists of seven phases arranged in a
sequential manner, where each phase is represented as a block and the arrows
between the blocks indicate the order in which the phases are carried out. The
output of one phase acts as the input to the next phase, starting from
Requirement Analysis at the top and ending with Deployment and Feedback at the
bottom. This structured approach ensures that the system is developed step by
step, in a planned and verifiable manner.

The methodology begins with **Requirement Analysis**, in which the existing
complaint systems and research papers related to civic issue reporting are
studied to identify their limitations. Based on this study, the functional
requirements of the proposed system are finalised, namely citizen
registration, complaint submission with photo, description and location,
AI-based classification, prioritisation, duplicate detection, routing,
complaint tracking, and an authority dashboard. The non-functional
requirements such as usability, security and the use of only free and
open-source tools are also decided in this phase.

The second phase is **Data Collection**, in which the data required to train
the machine learning models is gathered. Two types of data are needed: image
data and text data. Image data consists of photographs belonging to the five
environmental complaint categories (waste dumping, water pollution, air
pollution, noise pollution and sewage overflow) along with an "Irrelevant"
category used for filtering spam. These images are collected from free and
openly licensed public datasets. Text data consists of complaint descriptions
written in the way citizens normally describe problems, which are prepared as
a labelled dataset with examples for each complaint type.

The third phase is **Data Preprocessing**, in which the collected data is
cleaned and converted into a form suitable for the models. For the text data,
the descriptions are cleaned and transformed into numerical features using the
TF-IDF technique, which measures the importance of each word and phrase in a
description. For the image data, the photographs are resized to a fixed input
size of 224 x 224 pixels and the pixel values are normalised to the range
expected by the model. Data augmentation techniques such as flipping, rotation
and zooming are also applied to the images to increase the variety of the
training data and reduce overfitting.

The fourth phase is **Model Development**, which is the core of the
methodology and consists of three parts as shown in the diagram — the Image
Model, the Text Model, and Priority Assignment. The *image model* is built
using transfer learning on MobileNetV2, a pre-trained convolutional neural
network, in which the learned feature-extraction layers of the network are
reused and a new classification layer is trained on the collected complaint
photos to predict the complaint type. The *text model* uses TF-IDF features
with a Logistic Regression classifier to predict the complaint type from the
written description. The predictions of the two models are then combined: if
both models agree, that type is accepted; if they disagree, the prediction
with the higher confidence is used; and if both predictions are weak
(confidence below 0.5), the complaint is flagged for manual review by the
authorities. Finally, *priority assignment* computes a priority score for
every valid complaint using a weighted formula that combines the seriousness
of the complaint type, the model confidence, the sensitivity of the location
(nearness to schools, hospitals and water bodies), the number of similar
complaints reported nearby, and the urgency of the words used in the
description. The score is mapped to three levels — High, Medium and Low.

The fifth phase is **System Development**, in which the trained models are
integrated into a working web application. This phase includes three
components as indicated in the block: the *Citizen Interface*, through which
citizens register, submit complaints and track their status; the *Routing*
module, which automatically forwards each complaint to the responsible
department based on its category; and the *Authority Dashboard*, which
displays complaints in priority order along with maps, charts and tools for
updating complaint status. In this phase the complaint data is also stored in
a database, and duplicate detection is implemented so that similar complaints
about the same issue are grouped under a single case.

The sixth phase is **Testing and Evaluation**, in which both the correctness
of the models and the working of the application are verified. The machine
learning models are evaluated on a held-out test set using accuracy,
precision, recall, F1-score and a confusion matrix. The application logic —
priority scoring, duplicate detection and routing — is verified using unit
tests, and the complete flow from complaint submission to resolution is tested
end to end.

The final phase is **Deployment and Feedback**, in which the system is
deployed on a local server and demonstrated with seeded demo data. Feedback
obtained from users and evaluators is used to fine-tune the system, such as
adjusting the priority weights and thresholds, which are kept configurable so
that they can be improved without changing the program code. This phase makes
the methodology iterative in practice, since feedback can lead to refinements
in the earlier phases.

## Fig. 2: Workflow of a Complaint from Submission to Resolution (brief)

Fig. 2 shows the runtime workflow of the system, that is, the path followed by
a single complaint inside the working application. A citizen first **submits a
complaint with a photo and GPS location**, which is validated and filtered for
spam or abusive content. The system then **identifies the type of complaint**
using the image and text models together. Next, a **priority is assigned**
based on the weighted scoring formula, taking seriousness, location
sensitivity, nearby similar reports and urgency into account. The complaint is
then **sent to the responsible department** (after duplicate complaints about
the same issue are merged into one case). Finally, at every stage of handling,
a **status update is sent to the citizen**, so the complaint remains trackable
until it is resolved. In short, Fig. 1 describes how the system is built,
while Fig. 2 describes how the finished system processes each complaint.
