// Violating cases for the no-entity-without-stable-identity eval; labels are in ../expect.yml. Never imported or run.

use uuid::Uuid;

struct CheckoutSession {
    checkout_id: String,
    items: Vec<String>,
    coupon: Option<String>,
}

impl CheckoutSession {
    fn new() -> Self {
        Self {
            checkout_id: Uuid::new_v4().to_string(),
            items: Vec::new(),
            coupon: None,
        }
    }

    fn apply_coupon(&mut self, coupon: String) {
        self.coupon = Some(coupon);
    }
}

fn same_checkout(left: &CheckoutSession, right: &CheckoutSession) -> bool {
    left.items.len() == right.items.len() && left.coupon == right.coupon
}

struct DraftMessage {
    text: String,
    draft_id: String,
}

impl DraftMessage {
    fn new(text: String) -> Self {
        Self {
            text,
            draft_id: Uuid::new_v4().to_string(),
        }
    }

    fn edited(&self, text: String) -> Self {
        Self {
            text,
            draft_id: Uuid::new_v4().to_string(),
        }
    }
}

struct Upload {
    upload_id: String,
    chunks: Vec<Vec<u8>>,
}

impl Upload {
    fn new() -> Self {
        Self {
            upload_id: Uuid::new_v4().to_string(),
            chunks: Vec::new(),
        }
    }

    fn add_chunk(&mut self, chunk: Vec<u8>) {
        self.chunks.push(chunk);
    }
}

fn finish(upload: Upload) -> Vec<u8> {
    upload.chunks.into_iter().flatten().collect()
}
