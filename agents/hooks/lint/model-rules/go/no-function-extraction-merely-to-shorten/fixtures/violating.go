package fixture

import "strings"

type Item struct {
	UnitPrice int
	Quantity  int
}

func lineTotal(unitPrice, quantity int) int {
	return unitPrice * quantity
}

func ReceiptTotal(items []Item) int {
	total := 0
	for _, item := range items {
		total += lineTotal(item.UnitPrice, item.Quantity)
	}
	return total
}

func joinURL(base, path string) string {
	return strings.TrimRight(base, "/") + "/" + strings.TrimLeft(path, "/")
}

func DownloadURL(base, path string) string {
	return joinURL(base, path)
}

func isLocalPath(path string) bool {
	return !strings.HasPrefix(path, "/")
}

func ReadLocal(path string, opener func(string) string) (string, bool) {
	if isLocalPath(path) {
		return opener(path), true
	}
	return "", false
}
