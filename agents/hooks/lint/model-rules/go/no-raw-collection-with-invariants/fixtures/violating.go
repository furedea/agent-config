package fixture

type Member struct {
	Name string
}

type Team struct {
	members []Member
}

func (t *Team) Join(member Member) error {
	for _, existing := range t.members {
		if existing.Name == member.Name {
			return errors.New("join team: member already present")
		}
	}
	if len(t.members) >= 12 {
		return errors.New("join team: at capacity")
	}
	t.members = append(t.members, member)
	return nil
}

type Line struct {
	SKU      string
	Quantity int
}

type Order struct {
	lines []Line
}

func (o *Order) AddLine(line Line) error {
	if line.Quantity <= 0 {
		return errors.New("add line: quantity must be positive")
	}
	o.lines = append(o.lines, line)
	return nil
}

type CashDrawer struct {
	notes map[int]int
}

func (d *CashDrawer) Dispense(denomination, count int) error {
	if count <= 0 {
		return errors.New("dispense: count must be positive")
	}
	if d.notes[denomination] < count {
		return errors.New("dispense: not enough notes in the drawer")
	}
	d.notes[denomination] -= count
	return nil
}

func (d *CashDrawer) Restock(denomination, count int) error {
	if count <= 0 {
		return errors.New("restock: count must be positive")
	}
	if denomination <= 0 {
		return errors.New("restock: denomination must be positive")
	}
	d.notes[denomination] += count
	return nil
}
