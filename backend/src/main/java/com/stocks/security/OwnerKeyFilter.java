package com.stocks.security;

import com.stocks.common.error.ErrorCode;
import com.stocks.contract.security.PlayerPrincipal;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.context.SecurityContext;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.core.context.SecurityContextHolderStrategy;
import org.springframework.security.web.util.matcher.RequestMatcher;
import org.springframework.web.filter.OncePerRequestFilter;

/**
 * The owner key ({@code X-Stocks-Owner-Key: stk_…}, scope {@code owner}): a human admin's own key that does admin and
 * bot-owner work without a browser session, so an assistant can run the league. It has its own header, so every rule
 * that keeps {@code Authorization} keys away from admin work (AdminSessionOnlyFilter, no ROLE_ADMIN for ordinary
 * keys) still holds; only a key whose scopes are exactly {@code owner} and whose player is an active human admin is
 * accepted, and only on the admin chain and {@code /me/bots/**}. Everything it does is audited as that admin.
 */
public final class OwnerKeyFilter extends OncePerRequestFilter {

  public static final String HEADER = "X-Stocks-Owner-Key";
  /** Requests carrying the owner-key header (CSRF does not apply: no cookie is involved). */
  public static final RequestMatcher PRESENT = request -> request.getHeader(HEADER) != null;

  private final ApiKeyAuthenticationProvider provider;
  private final ProblemWriter problems;
  private final AuthFailureLimiter failures;
  private final SecurityContextHolderStrategy contexts = SecurityContextHolder.getContextHolderStrategy();

  public OwnerKeyFilter(ApiKeyAuthenticationProvider provider, ProblemWriter problems, RateLimitServiceImpl limits) {
    this.provider = provider;
    this.problems = problems;
    this.failures = new AuthFailureLimiter(limits, problems);
  }

  @Override
  protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain)
      throws ServletException, IOException {
    String token = request.getHeader(HEADER);
    if (token == null) {
      chain.doFilter(request, response);
      return;
    }
    if (failures.refuse(request, response)) {
      return;
    }
    Authentication result;
    try {
      result = provider.authenticate(new ApiKeyAuthenticationToken(token.trim()));
    } catch (ApiKeyAuthenticationException e) {
      contexts.clearContext();
      if (failures.charge(request, response)) {
        return;
      }
      problems.write(request, response, e.code(), e.getMessage());
      return;
    }
    if (!(result.getPrincipal() instanceof PlayerPrincipal p) || !p.ownerKey()) {
      contexts.clearContext();
      problems.write(request, response, ErrorCode.FORBIDDEN,
          "Only an owner key (scope owner, of an active human admin) goes in " + HEADER + ".");
      return;
    }
    SecurityContext context = contexts.createEmptyContext();
    context.setAuthentication(result);
    contexts.setContext(context);
    chain.doFilter(request, response);
  }
}
