package fixture

import "github.com/google/uuid"

type CheckoutSession struct {
	CheckoutID string
	Items      []string
	Coupon     string
}

func NewCheckoutSession() CheckoutSession {
	return CheckoutSession{CheckoutID: uuid.NewString()}
}

func (s *CheckoutSession) ApplyCoupon(coupon string) {
	s.Coupon = coupon
}

func SameCheckout(left, right CheckoutSession) bool {
	return len(left.Items) == len(right.Items) && left.Coupon == right.Coupon
}

type DraftMessage struct {
	DraftID string
	Text    string
}

func NewDraftMessage(text string) DraftMessage {
	return DraftMessage{DraftID: uuid.NewString(), Text: text}
}

func Edited(draft DraftMessage, text string) DraftMessage {
	return DraftMessage{DraftID: uuid.NewString(), Text: text}
}

type Upload struct {
	UploadID string
	chunks   [][]byte
}

func NewUpload() Upload {
	return Upload{UploadID: uuid.NewString()}
}

func (u *Upload) AddChunk(chunk []byte) {
	u.chunks = append(u.chunks, chunk)
}

func FinishUpload(upload Upload) []byte {
	var joined []byte
	for _, chunk := range upload.chunks {
		joined = append(joined, chunk...)
	}
	return joined
}
