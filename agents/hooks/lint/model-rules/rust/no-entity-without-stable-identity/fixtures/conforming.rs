// Conforming cases for the no-entity-without-stable-identity eval; labels are in ../expect.yml. Never imported or run.

use std::collections::HashMap;

struct Account {
    account_id: String,
    balance: i64,
}

impl Account {
    fn new(account_id: String) -> Self {
        Self {
            account_id,
            balance: 0,
        }
    }

    fn deposit(&mut self, cents: i64) {
        self.balance += cents;
    }
}

fn find_account<'a>(accounts: &'a HashMap<String, Account>, account_id: &str) -> Option<&'a Account> {
    accounts.get(account_id)
}

struct Order {
    order_id: String,
    status: String,
}

impl Order {
    fn new(order_id: String) -> Self {
        Self {
            order_id,
            status: "placed".to_string(),
        }
    }

    fn advance(&mut self) {
        self.status = "shipped".to_string();
    }
}

fn track_order<'a>(orders: &'a HashMap<String, Order>, order_id: &str) -> Option<&'a str> {
    orders.get(order_id).map(|order| order.status.as_str())
}

struct Customer {
    customer_id: String,
    name: String,
}

fn merge_customers(customers: Vec<Customer>) -> Vec<Customer> {
    let mut by_id = HashMap::new();
    for customer in customers {
        by_id.insert(customer.customer_id.clone(), customer);
    }
    by_id.into_values().collect()
}
