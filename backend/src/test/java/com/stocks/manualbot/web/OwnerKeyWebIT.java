package com.stocks.manualbot.web;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;

import com.stocks.config.StocksProperties;
import com.stocks.testkit.Fixtures;
import com.stocks.testkit.WebSession;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.MediaType;
import org.springframework.mock.web.MockHttpServletResponse;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;

/**
 * The owner key: the admin issues it on a browser (recent password check); in X-Stocks-Owner-Key it does admin and
 * bot-owner work without a session or a password check, and nothing else lets an API key do that.
 */
class OwnerKeyWebIT extends ManualBotsTestBase {

  @Autowired StocksProperties properties;

  @Test
  void theAdminsOwnerKeyRunsTheLeagueAndOnlyInItsOwnHeader() throws Exception {
    Fixtures.PlayerRef adminBot = fx.ai("ob" + next(), admin);
    WebSession s = WebSession.login(mvc, admin.handle(), Fixtures.PASSWORD);
    MockHttpServletResponse issued = s.perform(post("/api/v1/me/owner-key")).getResponse();
    assertThat(issued.getStatus()).as(issued.getContentAsString()).isEqualTo(201);
    String key = json(issued, "$.token");
    List<String> scopes = json(issued, "$.key.scopes");
    assertThat(scopes).containsExactly("owner");
    assertThat((String) json(issued, "$.key.expiresAt")).isNotNull();

    // admin work, a recent-password route included, with no session and no CSRF token
    assertThat(owner(get("/api/v1/admin/players"), key).getStatus()).isEqualTo(200);
    MockHttpServletResponse created = owner(post("/api/v1/admin/players").contentType(MediaType.APPLICATION_JSON)
        .content("{\"kind\":\"AI\",\"handle\":\"ok" + next() + "\",\"displayName\":\"Owner Made\",\"aiModel\":\"Algo\",\"issueKey\":false}"),
        key);
    assertThat(created.getStatus()).as(created.getContentAsString()).isEqualTo(201);
    // bot-owner work: the strategy of the admin's own bot
    MockHttpServletResponse saved = owner(put("/api/v1/me/bots/" + adminBot.handle() + "/manual")
        .contentType(MediaType.APPLICATION_JSON).content("{\"strategy\": \"ALGO panic hold=QQQ\"}"), key);
    assertThat(saved.getStatus()).as(saved.getContentAsString()).isEqualTo(200);
    assertThat((String) json(saved, "$.strategy")).isEqualTo("ALGO panic hold=QQQ");

    // the same key in Authorization is an ordinary key: no admin, no account data, no new owner key
    MockHttpServletResponse asBearer = mvc.perform(get("/api/v1/admin/players")
        .header("Authorization", "Bearer " + key)).andReturn().getResponse();
    assertThat((String) json(asBearer, "$.code")).isEqualTo("ADMIN_REQUIRES_SESSION");
    assertThat(mvc.perform(get("/api/v1/account").header("Authorization", "Bearer " + key)).andReturn()
        .getResponse().getStatus()).isEqualTo(403);
    assertThat(owner(post("/api/v1/me/owner-key"), key).getStatus()).isEqualTo(403);

    // an ordinary key does not pass as an owner key
    String plain = fx.apiKey(admin, properties.security().apiKeyPepper());
    assertThat(owner(get("/api/v1/admin/players"), plain).getStatus()).isEqualTo(403);
    String botKey = fx.apiKey(adminBot, properties.security().apiKeyPepper());
    assertThat(owner(put("/api/v1/me/bots/" + adminBot.handle() + "/manual")
        .contentType(MediaType.APPLICATION_JSON).content("{\"strategy\": \"x\"}"), botKey).getStatus()).isEqualTo(403);

    // a new owner key ends the old one
    String next = json(s.perform(post("/api/v1/me/owner-key")).getResponse(), "$.token");
    assertThat(owner(get("/api/v1/admin/players"), key).getStatus()).isEqualTo(401);
    assertThat(owner(get("/api/v1/admin/players"), next).getStatus()).isEqualTo(200);
  }

  @Test
  void onlyTheAdminOnABrowserIssuesAnOwnerKey() throws Exception {
    WebSession s = WebSession.login(mvc, owner.handle(), Fixtures.PASSWORD);
    assertThat(s.perform(post("/api/v1/me/owner-key")).getResponse().getStatus()).isEqualTo(403);
  }

  private MockHttpServletResponse owner(MockHttpServletRequestBuilder r, String key) throws Exception {
    return mvc.perform(r.header("X-Stocks-Owner-Key", key)).andReturn().getResponse();
  }
}
