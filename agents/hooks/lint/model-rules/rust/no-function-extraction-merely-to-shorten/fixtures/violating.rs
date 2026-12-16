// Violating cases for the no-function-extraction-merely-to-shorten eval; labels are in ../expect.yml. Never imported or run.

struct Item {
    unit_price: i64,
    quantity: i64,
}

fn line_total(unit_price: i64, quantity: i64) -> i64 {
    unit_price * quantity
}

fn receipt_total(items: &[Item]) -> i64 {
    items.iter().map(|item| line_total(item.unit_price, item.quantity)).sum()
}

fn join_url(base: &str, path: &str) -> String {
    format!(
        "{}/{}",
        base.trim_end_matches('/'),
        path.trim_start_matches('/')
    )
}

fn download_url(base: &str, path: &str) -> String {
    join_url(base, path)
}

fn is_local_path(path: &str) -> bool {
    !path.starts_with('/')
}

fn read_local(path: &str, opener: impl Fn(&str) -> String) -> Option<String> {
    if is_local_path(path) {
        Some(opener(path))
    } else {
        None
    }
}
