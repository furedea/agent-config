// Violating cases for the parse-raw-input-once-at-boundary eval; labels are in ../expect.yml. Never imported or run.

use serde_json::{Map, Value};

fn apply_discount(payload: &Value) -> Result<u32, String> {
    let raw = payload
        .get("discount")
        .and_then(Value::as_str)
        .ok_or_else(|| "apply discount: missing discount".to_string())?;
    let percent: u32 = raw
        .trim_end_matches('%')
        .parse()
        .map_err(|_| "apply discount: bad percentage".to_string())?;
    if percent > 100 {
        return Err("apply discount: percentage above 100".to_string());
    }
    Ok(percent)
}

fn quantity_from_value(value: &Value) -> Result<u32, String> {
    let raw = value
        .get("quantity")
        .and_then(Value::as_str)
        .ok_or_else(|| "quantity from value: missing quantity".to_string())?;
    let quantity: u32 = raw
        .trim()
        .parse()
        .map_err(|_| "quantity from value: bad quantity".to_string())?;
    if quantity == 0 {
        return Err("quantity from value: quantity must be positive".to_string());
    }
    Ok(quantity)
}

fn price_from_value(value: &Value) -> Result<u64, String> {
    let raw = value
        .get("price_cents")
        .and_then(Value::as_str)
        .ok_or_else(|| "price from value: missing price_cents".to_string())?;
    let price_cents: u64 = raw
        .trim()
        .parse()
        .map_err(|_| "price from value: bad price_cents".to_string())?;
    if price_cents == 0 {
        return Err("price from value: price must be positive".to_string());
    }
    Ok(price_cents)
}

fn retry_limit_from_fields(fields: &Map<String, Value>) -> Result<u32, String> {
    let raw = fields
        .get("retries")
        .and_then(Value::as_str)
        .ok_or_else(|| "retry limit: missing retries".to_string())?;
    let retries: u32 = raw
        .parse()
        .map_err(|_| "retry limit: bad retries".to_string())?;
    if retries > 10 {
        return Err("retry limit: retries must be at most 10".to_string());
    }
    Ok(retries)
}
