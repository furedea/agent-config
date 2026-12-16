package fixture

type PlaceOrderParams struct {
	SKU       string
	Quantity  int
	Coupon    string
}

type ChargeArgs struct {
	CardToken   string
	AmountCents int
}

type ShippingOptions struct {
	Speed     string
	GiftWrap  bool
	AddressID int
}

func PlaceOrder(params PlaceOrderParams) {
	charge(params.SKU, params.Quantity)
}

func ChargeCard(args ChargeArgs) {
	charge(args.CardToken, args.AmountCents)
}

func SendParcel(options ShippingOptions) {
	dispatch(options.Speed, options.AddressID)
}

func Checkout(options map[string]any) {
	sku, _ := options["sku"].(string)
	quantity, _ := options["quantity"].(int)
	charge(sku, quantity)
}
