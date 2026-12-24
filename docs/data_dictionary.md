# Feature dictionary

The 61 model features, in the order of [`feature_order_v1.json`](../models/champion/feature_order_v1.json). In the code every name starts with `numeric__`.

The reference definition is [`offline.py`](../src/fraud_detection/feature_engineering/offline.py). The builders in [`builders/`](../src/fraud_detection/feature_engineering/builders/) give the same values when scoring; [`test_feature_parity.py`](../tests/test_feature_parity.py) checks this.

"Earlier" means recorded before this transaction, whatever time it claims. Time differences are taken to the recorded transaction that is closest in time. For transactions that arrive in time order, this is the same as in training. ε is 0.00001. All times are UTC.

| # | Feature | Definition |
| ---: | :--- | :--- |
| 1 | `Amount_Paid` | Amount sent, in the payment currency |
| 2 | `Amount_Received` | Amount received, in the receiving currency |
| 3 | `is_amount_outlier` | 1 if Amount_Paid > 10,000 |
| 4 | `amount_paid` | Copy of Amount_Paid (the champion was trained with both) |
| 5 | `amount_received` | Copy of Amount_Received |
| 6 | `amount_difference` | Amount_Paid − Amount_Received |
| 7 | `amount_ratio` | Amount_Paid / (Amount_Received + ε) |
| 8 | `log_amount` | ln(Amount_Paid + 1) |
| 9 | `self_transfer_flag` | 1 if sender and receiver are the same account |
| 10 | `cross_bank_flag` | 1 if the banks differ |
| 11 | `high_value_flag` | 1 if Amount_Paid ≥ 10,000 |
| 12 | `zero_amount_flag` | 1 if Amount_Paid = 0 |
| 13 | `currency_mismatch_flag` | 1 if the currencies differ |
| 14 | `payment_format_encoded` | How often the payment format occurs in the training data |
| 15 | `hour` | Hour, 0–23 |
| 16 | `weekday` | 1 = Monday … 7 = Sunday |
| 17 | `month` | Month, 1–12 |
| 18 | `quarter` | Quarter, 1–4 |
| 19 | `weekend_flag` | 1 on Saturday and Sunday |
| 20 | `business_hours_flag` | 1 from 08:00 to 17:59 |
| 21 | `night_transaction_flag` | 1 from 22:00 to 05:59 |
| 22 | `sin_hour` | sin(2π · hour / 24) |
| 23 | `cos_hour` | cos(2π · hour / 24) |
| 24 | `sin_day` | sin(2π · weekday / 7) |
| 25 | `cos_day` | cos(2π · weekday / 7) |
| 26 | `account_transaction_count` | Number of earlier transactions of the sender (n) |
| 27 | `account_total_paid` | Sum of the sender's earlier amounts |
| 28 | `account_total_received` | Sum of earlier amounts received by the **receiver** |
| 29 | `account_avg_amount` | account_total_paid / (n + ε) |
| 30 | `account_max_amount` | Largest earlier amount of the sender, 0 without history |
| 31 | `account_min_amount` | Smallest earlier amount of the sender, 0 without history |
| 32 | `ratio_to_account_average` | Amount_Paid / (account_avg_amount + ε) |
| 33 | `ratio_to_account_max` | Amount_Paid / (account_max_amount + ε) |
| 34 | `account_net_flow` | account_total_paid − account_total_received |
| 35 | `seconds_since_last_tx` | Seconds since the sender's previous transaction, 999,999 without history |
| 36 | `receiver_seconds_since_last_tx` | The same for transactions into the receiver |
| 37 | `rapid_transfer_flag` | 1 if seconds_since_last_tx ≤ 300 |
| 38 | `days_since_last_transaction` | seconds_since_last_tx / 86,400 |
| 39 | `receiver_rapid_flag` | 1 if receiver_seconds_since_last_tx ≤ 300 |
| 40 | `amount_zscore` | (Amount_Paid − mean) / standard deviation over all earlier transactions. For the champion these totals are an estimate, because they were not saved. |
| 41 | `account_variance` | Population variance of the sender's earlier amounts |
| 42 | `account_std` | √ account_variance |
| 43 | `coefficient_of_variation` | account_std / (account_avg_amount + ε) |
| 44 | `bank_fraud_rate` | Earlier transactions of the sending bank / (n + ε). The name is historical; **it is not a fraud rate**. |
| 45 | `payment_format_risk` | Earlier transactions with this format / (n + ε). Not a risk score. |
| 46 | `currency_risk` | Earlier transactions in this payment currency / (n + ε). Not a risk score. |
| 47 | `sender_out_degree` | Same value as account_transaction_count |
| 48 | `receiver_in_degree` | Number of earlier transactions into the receiver |
| 49 | `unique_counterparties` | Distinct earlier receivers of the sender, plus 1 |
| 50 | `lag_amount_1` | Sender's previous amount, else 0 |
| 51 | `lag_amount_2` | Amount two transactions ago, else 0 |
| 52 | `lag_amount_5` | Amount five transactions ago, else 0 |
| 53 | `rolling_mean_5` | Mean of the last 5 amounts, 0 if there are fewer |
| 54 | `rolling_mean_20` | Mean of the last 20 amounts, 0 if there are fewer |
| 55 | `rolling_std_5` | Sample standard deviation of the last 5 amounts |
| 56 | `rolling_max_5` | Maximum of the last 5 amounts |
| 57 | `rolling_min_5` | Minimum of the last 5 amounts |
| 58 | `rolling_sum_5` | Sum of the last 5 amounts |
| 59 | `rolling_sum_20` | Sum of the last 20 amounts |
| 60 | `amount_diff_lag1` | Amount_Paid − lag_amount_1 |
| 61 | `amount_diff_rolling5` | Amount_Paid − rolling_mean_5 |
