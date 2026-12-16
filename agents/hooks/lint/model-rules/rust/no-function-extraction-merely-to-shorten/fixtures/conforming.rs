// Conforming cases for the no-function-extraction-merely-to-shorten eval; labels are in ../expect.yml. Never imported or run.

struct Customer {
    years: u32,
}

fn discount_rate_for(customer: Option<&Customer>) -> f64 {
    let Some(customer) = customer else {
        return 0.0;
    };
    if customer.years >= 10 {
        0.2
    } else if customer.years >= 2 {
        0.1
    } else {
        0.0
    }
}

fn flatten_tree(roots: &[Entry]) -> Vec<Entry> {
    let mut flat = Vec::new();
    for root in roots {
        flat.push(root.clone());
        flat.extend(flatten_tree(&root.children));
    }
    flat
}

fn with_tax(price: f64) -> f64 {
    price * 1.1
}

fn parse_duration(text: &str) -> Result<i64, String> {
    let mut total = 0;
    let mut number = String::new();
    for character in text.trim().chars() {
        if character.is_ascii_digit() {
            number.push(character);
        } else if let Some(unit) = match character {
            's' => Some(1),
            'm' => Some(60),
            'h' => Some(3600),
            'd' => Some(86400),
            _ => None,
        } {
            if number.is_empty() {
                return Err(format!("cannot parse duration {text}: missing number"));
            }
            let value: i64 = number.parse().map_err(|_| "cannot parse duration: bad number".to_string())?;
            total += value * unit;
            number.clear();
        } else {
            return Err(format!("cannot parse duration {text}: unexpected character {character}"));
        }
    }
    if !number.is_empty() {
        return Err(format!("cannot parse duration {text}: missing unit after {number}"));
    }
    Ok(total)
}
