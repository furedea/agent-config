// Conforming cases for the no-parameter-mirror-type eval; labels are in ../expect.yml. Never imported or run.

use std::collections::HashMap;

struct SearchParams {
    query: String,
    limit: usize,
}

impl SearchParams {
    fn new(query: String, limit: usize) -> Result<Self, String> {
        if !(1..=100).contains(&limit) {
            return Err(format!("cannot search with limit {limit}: must be between 1 and 100"));
        }
        Ok(Self { query, limit })
    }
}

fn search(params: &SearchParams) -> Vec<String> {
    run_query(&params.query, params.limit)
}

fn count_matches(params: &SearchParams) -> usize {
    search(params).len()
}

fn render(template: &str, context: &HashMap<String, String>) -> String {
    let mut result = template.to_string();
    for (key, value) in context {
        result = result.replace(&format!("{{{key}}}"), value);
    }
    result
}

fn midpoint(pair: (f64, f64)) -> f64 {
    (pair.0 + pair.1) / 2.0
}

fn headers_for(token: &str) -> HashMap<String, String> {
    HashMap::from([("Authorization".to_string(), format!("Bearer {token}"))])
}
