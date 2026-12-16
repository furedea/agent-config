package fixture

type SearchParams struct {
	Query string
	Limit int
}

func NewSearchParams(query string, limit int) (SearchParams, error) {
	if limit < 1 || limit > 100 {
		return SearchParams{}, fmt.Errorf("cannot search with limit %d: must be between 1 and 100", limit)
	}
	return SearchParams{Query: query, Limit: limit}, nil
}

func Search(params SearchParams) []string {
	return runQuery(params.Query, params.Limit)
}

func CountMatches(params SearchParams) int {
	return len(Search(params))
}

func Render(template string, context map[string]string) string {
	result := template
	for key, value := range context {
		result = strings.ReplaceAll(result, "{"+key+"}", value)
	}
	return result
}

func Midpoint(coords [2]float64) float64 {
	return (coords[0] + coords[1]) / 2
}

func HeadersFor(token string) map[string]string {
	return map[string]string{"Authorization": "Bearer " + token}
}
