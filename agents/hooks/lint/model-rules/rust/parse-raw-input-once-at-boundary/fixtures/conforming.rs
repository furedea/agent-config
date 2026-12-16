// Conforming cases for the parse-raw-input-once-at-boundary eval; labels are in ../expect.yml. Never imported or run.

use serde_json::{Map, Value};

fn parse_order(raw: &str) -> Result<Order, String> {
    let order: Order = serde_json::from_str(raw).map_err(|error| format!("parse order: {error}"))?;
    order.validate()?;
    Ok(order)
}

fn parse_amount(raw: &str) -> Result<Amount, String> {
    let amount: Amount = serde_json::from_str(raw).map_err(|error| format!("parse amount: {error}"))?;
    amount.validate()?;
    Ok(amount)
}

fn load_settings(raw: &str) -> Result<Settings, String> {
    let settings: Settings = serde_json::from_str(raw).map_err(|error| format!("load settings: {error}"))?;
    settings.validate()?;
    Ok(settings)
}

fn lookup_setting<'a>(values: &'a Map<String, Value>, key: &str) -> Option<&'a Value> {
    values.get(key)
}
