package fixture

type Member struct {
	Name string
}

type MemberList struct {
	members []Member
}

func (m *MemberList) Add(member Member) error {
	for _, existing := range m.members {
		if existing.Name == member.Name {
			return errors.New("add member: already present")
		}
	}
	m.members = append(m.members, member)
	return nil
}

func (m *MemberList) Names() []string {
	names := make([]string, 0, len(m.members))
	for _, member := range m.members {
		names = append(names, member.Name)
	}
	return names
}

type CsvRow struct {
	cells []string
}

type EventLog struct {
	entries []string
}

func (l *EventLog) Record(entry string) {
	l.entries = append(l.entries, entry)
}

type Invoice struct {
	lines []string
}

func (i *Invoice) LineCount() int {
	return len(i.lines)
}
