package fixture

import "strconv"

type Customer struct {
	Years int
}

func discountRateFor(customer *Customer) float64 {
	if customer == nil {
		return 0
	}
	if customer.Years >= 10 {
		return 0.2
	}
	if customer.Years >= 2 {
		return 0.1
	}
	return 0
}

type Entry struct {
	Children []Entry
}

func flattenTree(roots []Entry) []Entry {
	flat := make([]Entry, 0, len(roots))
	for _, root := range roots {
		flat = append(flat, root)
		flat = append(flat, flattenTree(root.Children)...)
	}
	return flat
}

func withTax(price float64) float64 {
	return price * 1.1
}

func ParseDuration(text string) int {
	units := map[byte]int{'s': 1, 'm': 60, 'h': 3600, 'd': 86400}
	total := 0
	number := ""
	for index := 0; index < len(text); index++ {
		char := text[index]
		if char >= '0' && char <= '9' {
			number += string(char)
		} else if unit, ok := units[char]; ok && number != "" {
			value, err := strconv.Atoi(number)
			if err != nil {
				panic("cannot parse duration: " + text)
			}
			total += value * unit
			number = ""
		} else {
			panic("cannot parse duration: unexpected input")
		}
	}
	if number != "" {
		panic("cannot parse duration: missing unit after " + number)
	}
	return total
}
