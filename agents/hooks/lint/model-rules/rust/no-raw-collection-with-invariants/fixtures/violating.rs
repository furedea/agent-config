// Violating cases for the no-raw-collection-with-invariants eval; labels are in ../expect.yml. Never imported or run.

use std::collections::{BTreeMap, VecDeque};

#[derive(Clone, PartialEq)]
struct Member {
    name: String,
}

pub struct Team {
    members: Vec<Member>,
}

impl Team {
    fn join(&mut self, member: Member) -> Result<(), String> {
        if self.members.contains(&member) {
            return Err(format!("cannot join {}: already a member", member.name));
        }
        if self.members.len() >= 12 {
            return Err("cannot join: the team is at capacity".to_string());
        }
        self.members.push(member);
        Ok(())
    }
}

struct Line {
    sku: String,
    quantity: i64,
}

pub struct Order {
    lines: Vec<Line>,
}

impl Order {
    fn add_line(&mut self, line: Line) -> Result<(), String> {
        if line.quantity <= 0 {
            return Err(format!("cannot add {}: quantity must be positive", line.sku));
        }
        self.lines.push(line);
        Ok(())
    }
}

pub struct CashDrawer {
    notes: BTreeMap<u32, usize>,
}

impl CashDrawer {
    fn dispense(&mut self, denomination: u32, count: usize) -> Result<(), String> {
        let available = self.notes.get(&denomination).copied().unwrap_or(0);
        if available < count {
            return Err("cannot dispense: not enough in the drawer".to_string());
        }
        self.notes.insert(denomination, available - count);
        Ok(())
    }
}

pub struct Playlist {
    tracks: Vec<String>,
    queue: VecDeque<String>,
}

impl Playlist {
    fn add(&mut self, track: String) -> Result<(), String> {
        if self.tracks.contains(&track) {
            return Err(format!("cannot add {track}: already in the playlist"));
        }
        self.tracks.push(track);
        self.tracks.sort();
        Ok(())
    }
}
