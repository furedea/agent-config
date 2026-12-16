// Violating cases for the no-parameter-mirror-type eval; labels are in ../expect.yml. Never imported or run.

use std::collections::HashMap;

struct PlaceOrderParams {
    sku: String,
    quantity: u32,
    coupon: Option<String>,
}

struct ShippingOptions {
    speed: String,
    gift_wrap: bool,
    address_id: u64,
}

fn place_order(params: &PlaceOrderParams) {
    charge(&params.sku, params.quantity);
}

fn send_parcel(options: &ShippingOptions) {
    dispatch(&options.speed, options.address_id);
}

fn checkout(options: &HashMap<String, String>) {
    let sku = options.get("sku").expect("missing sku");
    let quantity = options.get("quantity").expect("missing quantity");
    charge(sku, quantity);
}

fn configure_retry(settings: (String, u32, bool)) {
    let (name, attempts, jitter) = settings;
    configure(name, attempts, jitter);
}
