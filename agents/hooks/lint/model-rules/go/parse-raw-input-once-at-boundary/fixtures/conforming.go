package fixture

import (
	"encoding/json"
	"strconv"
)

func ParseOrder(raw []byte) (Order, error) {
	var order Order
	if err := json.Unmarshal(raw, &order); err != nil {
		return Order{}, fmt.Errorf("parse order: %w", err)
	}
	if err := order.Validate(); err != nil {
		return Order{}, fmt.Errorf("parse order: %w", err)
	}
	return order, nil
}

func ParsePort(text string) (Port, error) {
	value, err := strconv.Atoi(text)
	if err != nil || value < 1 || value > 65535 {
		return 0, fmt.Errorf("parse port %q: must be between 1 and 65535", text)
	}
	return Port(value), nil
}

func ParseSettings(raw []byte) (Settings, error) {
	var settings Settings
	if err := json.Unmarshal(raw, &settings); err != nil {
		return Settings{}, fmt.Errorf("parse settings: %w", err)
	}
	if err := settings.Validate(); err != nil {
		return Settings{}, fmt.Errorf("parse settings: %w", err)
	}
	return settings, nil
}

func LookupSetting(values map[string]any, key string) (any, bool) {
	value, ok := values[key]
	return value, ok
}
