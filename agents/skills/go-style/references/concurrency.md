# Concurrency

- Every goroutine has a defined owner and a termination path (context cancellation, closed
    channel, or `WaitGroup`); do not start a goroutine nobody waits for.
- Parallel work returning errors: `errgroup.WithContext` propagates the first error and cancels
    the context; wrap the `g.Wait()` error, e.g. `fmt.Errorf("fetch all: %w", err)`.
- The sender closes a channel, never the receiver; do not close a channel from several senders.
- Place a `sync.Mutex` directly above the fields it guards and document the guarded set.
- Prefer passing data over sharing memory; use a mutex only when the state is truly shared.
