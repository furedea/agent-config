// Conforming cases for the no-raw-collection-with-invariants eval; labels are in ../expect.yml. Never imported or run.

#[derive(Clone, PartialEq)]
struct Member {
    name: String,
}

pub struct MemberList {
    members: Vec<Member>,
}

impl MemberList {
    fn new() -> Self {
        Self { members: Vec::new() }
    }

    fn add(&mut self, member: Member) {
        self.members.push(member);
    }

    fn remove(&mut self, name: &str) -> bool {
        let before = self.members.len();
        self.members.retain(|member| member.name != name);
        self.members.len() != before
    }

    fn contains(&self, name: &str) -> bool {
        self.members.iter().any(|member| member.name == name)
    }

    fn len(&self) -> usize {
        self.members.len()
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
