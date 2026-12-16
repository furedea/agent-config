/** Violating cases for the no-parameter-mirror-type eval; labels are in ../expect.yml. Never imported or run. */

interface PlaceOrderParams {
  sku: string;
  quantity: number;
  coupon?: string;
}

class ShippingOptions {
  speed = "";
  giftWrap = false;
  addressId = 0;
}

function placeOrder(params: PlaceOrderParams): void {
  charge(params.sku, params.quantity);
}

function sendParcel(options: ShippingOptions): void {
  dispatch(options.speed, options.addressId);
}

function checkout(options: { sku: string; quantity: number }): void {
  placeOrder({ sku: options.sku, quantity: options.quantity });
}

function configureRetry(settings: [name: string, attempts: number, jitter: boolean]): void {
  const [name, attempts, jitter] = settings;
  configure(name, attempts, jitter);
}
