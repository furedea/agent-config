// Conforming cases for the no-raw-collection-with-invariants eval; labels are in ../expect.yml. Never imported or run.

#[derive(Clone, PartialEq)]
struct Member {
    name: String,
}

pub struct MemberList {
    members: Vec<Member>,
}

impl MemberList {
    fn add(&mut self, member: Member) -> Result<(), String> {
        if self.members.contains(&member) {
            return Err(format!("cannot add {}: already a member", member.name));
        }
        self.members.push(member);
        Ok(())
    }

    fn names(&self) -> Vec<&str> {
        self.members.iter().map(|member| member.name.as_str()).collect()
    }
}

pub struct CsvRow {
    pub cells: Vec<String>,
}

pub struct EventLog {
    entries: Vec<String>,
}

impl EventLog {
    fn record(&mut self, entry: String) {
        self.entries.push(entry);
    }
}

pub struct Invoice {
    lines: Vec<String>,
}

impl Invoice {
    fn line_count(&self) -> usize {
        self.lines.len()
    }
}
