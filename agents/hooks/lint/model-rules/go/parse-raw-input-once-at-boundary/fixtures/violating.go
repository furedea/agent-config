package fixture

import (
	"encoding/json"
	"strconv"
)

type Order struct {
	ID       string
	Quantity int
}

func DecodeOrder(raw []byte) (Order, error) {
	var payload map[string]any
	if err := json.Unmarshal(raw, &payload); err != nil {
		return Order{}, err
	}
	return orderFromFields(payload)
}

func orderFromFields(fields map[string]any) (Order, error) {
	id, ok := fields["id"].(string)
	if !ok || id == "" {
		return Order{}, errors.New("order from fields: missing id")
	}
	quantity, err := strconv.Atoi(fields["quantity"].(string))
	if err != nil || quantity <= 0 {
		return Order{}, errors.New("order from fields: bad quantity")
	}
	return Order{ID: id, Quantity: quantity}, nil
}

func ApplyDiscount(fields map[string]any) (int, error) {
	raw, ok := fields["discount"].(string)
	if !ok {
		return 0, errors.New("apply discount: missing discount")
	}
	percent, err := strconv.Atoi(strings.TrimSuffix(raw, "%"))
	if err != nil || percent < 0 || percent > 100 {
		return 0, errors.New("apply discount: bad percentage")
	}
	return percent, nil
}

func DecodeUser(raw []byte) (User, error) {
	var values map[string]string
	if err := json.Unmarshal(raw, &values); err != nil {
		return User{}, err
	}
	age, err := strconv.Atoi(values["age"])
	if err != nil || age < 0 {
		return User{}, errors.New("decode user: bad age")
	}
	if values["name"] == "" {
		return User{}, errors.New("decode user: missing name")
	}
	return User{Name: values["name"], Age: age}, nil
}
