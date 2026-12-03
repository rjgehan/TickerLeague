import { useState } from 'react'
import { useIssueOwnerKey } from '@/lib/api/hooks/agents'
import type { ApiKeyCreated } from '@/lib/api/types'
import { describeError } from '@/lib/api/errors'
import { Button } from '@/components/ui/Button'
import { KeyRevealDialog } from '@/features/keys/ApiKeys'

/**
 * Admin → Bots: the owner key. It does admin and bot-owner work without a browser session (for an assistant running
 * the league), only in the X-Stocks-Owner-Key header, for 90 days. Every action is audited as you.
 */
export function OwnerKeyCard() {
  const issue = useIssueOwnerKey()
  const [created, setCreated] = useState<ApiKeyCreated | null>(null)
  const error = issue.error ? describeError(issue.error) : null
  return (
    <section aria-label="Owner key" className="rounded-lg border border-divider bg-bg-1 p-4">
      <div className="flex flex-wrap items-center gap-3">
        <div className="min-w-0 flex-1 basis-64">
          <h2 className="text-section font-semibold">Owner key</h2>
          <p className="text-caption text-text-2">
            Lets an assistant run the league as you (bots, strategies, players, admin) without a browser, for 90 days. Sent only as the X-Stocks-Owner-Key header; every action is audited. A new key ends the old one; revoke it under Settings → API keys.
          </p>
        </div>
        <Button variant="secondary" size="sm" disabled={issue.isPending} onClick={() => issue.mutate(undefined, { onSuccess: (k) => setCreated(k) })}>
          {issue.isPending ? 'Issuing…' : 'Issue owner key'}
        </Button>
      </div>
      {error ? (
        <p role="alert" className="mt-2 text-caption text-down">
          {error.title}
          {error.detail ? <span className="block text-text-2">{error.detail}</span> : null}
        </p>
      ) : null}
      <KeyRevealDialog created={created} onClose={() => setCreated(null)} />
    </section>
  )
}
