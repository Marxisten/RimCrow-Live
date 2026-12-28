// The desktop client's subscription is independent of file and download dates.
export function subscriptionTime(mod) {
  const raw = mod?.time_subscribed ?? mod?.steam_status?.time_subscribed
  const ms = Number(raw)
  return Number.isFinite(ms) && ms > 0 && ms <= 8640000000000000 ? ms : 0
}

export function isObservedSubscription(mod) {
  return (mod?.subscription_time_source ?? mod?.steam_status?.subscription_time_source) === 'observed'
}

// Keep missing dates at the bottom in both directions, and keep ties stable.
export function compareTimes(left, right, ascending) {
  if (!left || !right) return Number(!left) - Number(!right)
  return ascending ? left - right : right - left
}

export function compareSubscriptions(a, b, ascending = false) {
  return compareTimes(subscriptionTime(a), subscriptionTime(b), ascending)
}
