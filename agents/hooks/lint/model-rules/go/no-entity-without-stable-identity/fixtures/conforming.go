package fixture

type Account struct {
	AccountID string
	Balance   int
}

func NewAccount(accountID string) *Account {
	return &Account{AccountID: accountID}
}

func (a *Account) Deposit(cents int) {
	a.Balance += cents
}

func FindAccount(accounts map[string]*Account, accountID string) *Account {
	return accounts[accountID]
}

type Order struct {
	OrderID string
	Status  string
}

func NewOrder(orderID string) *Order {
	return &Order{OrderID: orderID, Status: "placed"}
}

func (o *Order) Advance() {
	o.Status = "shipped"
}

func TrackOrder(orders map[string]*Order, orderID string) string {
	return orders[orderID].Status
}

type Customer struct {
	CustomerID string
	Name       string
}

func MergeCustomers(customers []Customer) []Customer {
	byID := make(map[string]Customer, len(customers))
	for _, customer := range customers {
		byID[customer.CustomerID] = customer
	}
	merged := make([]Customer, 0, len(byID))
	for _, customer := range byID {
		merged = append(merged, customer)
	}
	return merged
}
