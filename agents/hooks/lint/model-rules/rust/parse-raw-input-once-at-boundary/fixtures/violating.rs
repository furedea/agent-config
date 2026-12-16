// Violating cases for the parse-raw-input-once-at-boundary eval; labels are in ../expect.yml. Never imported or run.

use serde_json::{Map, Value};

fn decode_order(raw: &str) -> Result<Order, String> {
    let value: Value = serde_json::from_str(raw).map_err(|error| format!("decode order: {error}"))?;
    let id = value
        .get("id")
        .and_then(Value::as_str)
        .filter(|id| !id.is_empty())
        .ok_or_else(|| "decode order: missing id".to_string())?;
    let quantity = value
        .get("quantity")
        .and_then(Value::as_u64)
        .filter(|quantity| *quantity > 0)
        .ok_or_else(|| "decode order: bad quantity".to_string())?;
    Ok(Order {
        id: id.to_string(),
        quantity,
    })
}

fn order_from_fields(fields: &Map<String, Value>) -> Result<Order, String> {
    let id = fields
        .get("id")
        .and_then(Value::as_str)
        .ok_or_else(|| "order from fields: missing id".to_string())?;
    let quantity = fields
        .get("quantity")
        .and_then(Value::as_u64)
        .ok_or_else(|| "order from fields: missing quantity".to_string())?;
    Ok(Order {
        id: id.to_string(),
        quantity,
    })
}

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

fn decode_user(raw: &str) -> Result<User, String> {
    let value: Value = serde_json::from_str(raw).map_err(|error| format!("decode user: {error}"))?;
    let name = value
        .get("name")
        .and_then(Value::as_str)
        .filter(|name| !name.is_empty())
        .ok_or_else(|| "decode user: missing name".to_string())?;
    let age = value
        .get("age")
        .and_then(Value::as_i64)
        .ok_or_else(|| "decode user: bad age".to_string())?;
    Ok(User {
        name: name.to_string(),
        age,
    })
}
