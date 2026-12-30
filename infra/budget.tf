# A mail before this costs real money. AWS updates budgets a few times a day, so it is a late warning, not a limit.
variable "alert_email" {
  type        = string
  description = "Gets a mail at 80% of 5 dollars a month, and when the forecast passes 5 dollars."
}

# It counts the whole account, so that something forgotten elsewhere shows up too.
resource "aws_budgets_budget" "monthly" {
  name         = "${local.name}-monthly"
  budget_type  = "COST"
  limit_amount = "5"
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  dynamic "notification" {
    for_each = { ACTUAL = 80, FORECASTED = 100 }
    content {
      comparison_operator        = "GREATER_THAN"
      notification_type          = notification.key
      subscriber_email_addresses = [var.alert_email]
      threshold                  = notification.value
      threshold_type             = "PERCENTAGE"
    }
  }
}
