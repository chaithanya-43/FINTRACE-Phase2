# FINTRACE fraud-type suggestion

The current report wizard can suggest UPI, card, loan-app, or investment fraud from an English incident description. TF-IDF represents single words and adjacent word pairs. A scikit-learn multinomial Logistic Regression model combines those features. The API loads the exported model coefficients and runs inference locally. It returns a suggestion only when the highest score and its lead over the next category meet thresholds selected on the validation set. The user can choose or change the category before the app creates the response plan.

## Synthetic evaluation

The [dataset](datasets/fraud-type-synthetic.csv) contains **312 fictional reports from 78 distinct scenarios**. Four phrasings of each scenario stay in the same split. No scenario appears across multiple splits. The generator and training logic are in [tests/train_fraud_type.py](tests/train_fraud_type.py).

| Split | Records | Purpose |
| --- | ---: | --- |
| Training | 128 | Fit the TF-IDF vocabulary and Logistic Regression on the four known labels |
| Validation | 64 | Select abstention thresholds, including 16 ambiguous reports |
| Test | 120 | Final evaluation using 96 known-category reports and 24 ambiguous reports |

| Metric on the held-out synthetic test set | Result |
| --- | ---: |
| Highest-scoring category accuracy on known reports | **96/96 (100%)** |
| Macro F1 on known reports | **1.00** |
| Known reports that received a suggestion | **81/96 (84.4%)** |
| Correct suggestions among those shown for known reports | **81/81 (100%)** |
| Correct suggestions among all shown, including ambiguous reports | **81/89 (91.0%)** |
| Ambiguous reports left for manual selection | **16/24 (66.7%)** |

There were eight suggestions on ambiguous reports. The known-category set has clear category cues and multiple phrasings per scenario. It gives a controlled demonstration and leaves real-world accuracy unverified. The dataset and current model are English. The controls and feedback are translated in the English, Telugu, and Hindi UI. [Full per-category metrics and confusion matrix](backend/models/fraud_type_metrics.json)

The backend regression suite passed all **14 tests** at **91.74%** statement coverage. The live API suggested UPI for the demo description, abstained on a vague report, and decrypted the same pre-migration demo evidence from `.env`. The disposable API test also verified that the suggestion endpoint returns `429` at its configured limit.

## Demo

1. Open **Report fraud** and expand **Not sure which fraud type to choose?**.
2. Enter `Someone sent me a fake refund request and I approved it in my payment app.`
3. Click **Suggest fraud type** and show **UPI**. The original choice stays selected until you click **Use this type**.
4. Expand **Fraud type benchmark** to show the test accuracy and the ambiguous-report result. Continue through the UPI questionnaire to show the tailored timeline.
5. For an abstention example, try `My balance looks wrong and I am not sure what happened.` FINTRACE asks you to choose the category.
