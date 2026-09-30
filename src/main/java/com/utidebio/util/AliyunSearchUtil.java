package com.utidebio.util;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.core.conditions.update.UpdateWrapper;
import com.utidebio.bean.Customer;
import com.utidebio.db.mapper.CustomerMapper;
import jakarta.annotation.PostConstruct;
import jakarta.annotation.Resource;
import org.jsoup.Jsoup;
import org.jsoup.nodes.Document;
import org.jsoup.nodes.Element;
import org.jsoup.select.Elements;
import org.springframework.stereotype.Component;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import static org.apache.commons.text.StringEscapeUtils.unescapeJson;
import static org.jsoup.internal.Normalizer.normalize;

@Component
public class AliyunSearchUtil {

    @Resource
    private CustomerMapper customerMapper;

    // 替换成你的 API Key
    private static final String API_KEY = "94NuRusRcWeDJxdUEv7yCzmMBLQYTXM2YTlhNzA2ZQ";
    private static final String URL = "https://cloud-iqs.aliyuncs.com/search/unified";

    private static final Pattern EMAIL_PATTERN =
            Pattern.compile("[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\\.[a-zA-Z]{2,}");
    private static final Pattern PHONE_PATTERN =
            Pattern.compile("\\(?\\d{3}\\)?[-.\\s]?\\d{3}[-.\\s]?\\d{4}");

    private static final double ADDRESS_SIMILARITY_THRESHOLD = 0.55;

//    @PostConstruct
    public void findCustomerWebSite() {

        LambdaQueryWrapper<Customer> customerLambdaQueryWrapper = new LambdaQueryWrapper<>();
        customerLambdaQueryWrapper.isNull(Customer::getWebsite
        );
        List<Customer> customerList = customerMapper.selectList(customerLambdaQueryWrapper);

        for (Customer customer : customerList) {
            String query = customer.getCustomerName();
            try {
                List<WebsitePicker.SearchItem> items = iqsSearch(query);
                if(items.isEmpty()){
                    continue;
                }
                // 第二步：WebsitePicker 选官网
                WebsitePicker.SearchItem best = WebsitePicker.pickBestWebsite(customer.getCustomerName(), customer.getCity(), customer.getState(), items);

                if (best != null) {
                    String website = extractDomain(best.link);
                    UpdateWrapper<Customer> updateWrapper = new UpdateWrapper<>();
                    updateWrapper.eq("customer_name",customer.getCustomerName());

                    Customer updateBean = new Customer();
                    updateBean.setWebsite(website);
                    updateBean.setWebsiteType("official");

                    customerMapper.update(updateBean, updateWrapper);
                    System.out.println(customer.getCustomerName() + " 选中官网: " + website);
                } else {
                    String website = items.get(0).link;
                    UpdateWrapper<Customer> updateWrapper = new UpdateWrapper<>();
                    updateWrapper.eq("customer_name",customer.getCustomerName());

                    Customer updateBean = new Customer();
                    updateBean.setWebsite(website);
                    updateBean.setWebsiteType("third");

                    customerMapper.update(updateBean, updateWrapper);
                    System.out.println(customer.getCustomerName() + " 选中第三方：" + website);
                }
            } catch (Exception e) {
                throw new RuntimeException(e);
            }
        }
    }

    private static double similarity(String a, String b) {
        if (a.isEmpty() && b.isEmpty()) return 1.0;
        if (a.isEmpty() || b.isEmpty()) return 0.0;
        int maxLen = Math.max(a.length(), b.length());
        return 1.0 - (double) levenshtein(a, b) / maxLen;
    }

    private static int levenshtein(String a, String b) {
        int[] prev = new int[b.length() + 1];
        int[] curr = new int[b.length() + 1];
        for (int j = 0; j <= b.length(); j++) prev[j] = j;
        for (int i = 1; i <= a.length(); i++) {
            curr[0] = i;
            for (int j = 1; j <= b.length(); j++) {
                int cost = a.charAt(i - 1) == b.charAt(j - 1) ? 0 : 1;
                curr[j] = Math.min(Math.min(curr[j - 1] + 1, prev[j] + 1), prev[j - 1] + cost);
            }
            int[] tmp = prev; prev = curr; curr = tmp;
        }
        return prev[b.length()];
    }

    // ============ 调 IQS 搜索，返回 SearchItem 列表 ============
    private static List<WebsitePicker.SearchItem> iqsSearch(String query) throws Exception {

        // 构造 JSON 请求体
        String jsonBody = "{"
                + "\"query\":\"" + escapeJson(query) + "\","
                + "\"engineType\":\"GlobalAdvanced\","
                + "\"numResults\":10,"
                + "\"contents\":{"
                +   "\"mainText\":false,"
                +   "\"markdownText\":false,"
                +   "\"richMainBody\":false,"
                +   "\"summary\":false,"
                +   "\"rerankScore\":true"
                + "}"
                + "}";

        HttpClient client = HttpClient.newBuilder()
                .connectTimeout(Duration.ofSeconds(15))
                .build();

        HttpRequest request = HttpRequest.newBuilder()
                .uri(URI.create(URL))
                .timeout(Duration.ofSeconds(30))
                .header("Authorization", "Bearer " + API_KEY)
                .header("Content-Type", "application/json")
                .POST(HttpRequest.BodyPublishers.ofString(jsonBody, StandardCharsets.UTF_8))
                .build();

        HttpResponse<String> response = client.send(
                request, HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8));

        if (response.statusCode() != 200) {
            throw new RuntimeException("IQS HTTP " + response.statusCode() + ": " + response.body());
        }

        return parseIqsResponse(response.body());
    }

    // 解析 IQS 返回 JSON，提取 pageItems
    private static List<WebsitePicker.SearchItem> parseIqsResponse(String body) {
        List<WebsitePicker.SearchItem> list = new ArrayList<>();
        // 简单解析：找 "pageItems":[...] 里的每个 {title,link,snippet}
        int idx = body.indexOf("\"pageItems\"");
        if (idx < 0) return list;

        // 逐个抓 "title":"..." "link":"..." "snippet":"..."
        // 用正则匹配每个对象块
        Pattern objPattern = Pattern.compile(
                "\\{\"title\":\"(.*?)\",\"link\":\"(.*?)\".*?\"snippet\":\"(.*?)\"");
        Matcher m = objPattern.matcher(body.substring(idx));
        while (m.find()) {
            String title = unescapeJson(m.group(1));
            String link = unescapeJson(m.group(2));
            String snippet = unescapeJson(m.group(3));
            list.add(new WebsitePicker.SearchItem(title, link, snippet));
        }
        return list;
    }

    // 简易 JSON 字符串转义，避免 query 里含引号或反斜杠时破坏 JSON
    private static String escapeJson(String s) {
        if (s == null) return "";
        StringBuilder sb = new StringBuilder();
        for (char c : s.toCharArray()) {
            switch (c) {
                case '"':  sb.append("\\\""); break;
                case '\\': sb.append("\\\\"); break;
                case '\n': sb.append("\\n");  break;
                case '\r': sb.append("\\r");  break;
                case '\t': sb.append("\\t");  break;
                default:
                    if (c < 0x20) {
                        sb.append(String.format("\\u%04x", (int) c));
                    } else {
                        sb.append(c);
                    }
            }
        }
        return sb.toString();
    }

    // ============ Jsoup 抓联系方式 ============
    static class ScrapeResult {
        String phone = "";
        String email = "";
        String contact = "";
        String addressText = "";
    }

    private static ScrapeResult scrapeContactInfo(String url) {
        ScrapeResult sr = new ScrapeResult();
        try {
            Document doc = Jsoup.connect(url)
                    .userAgent("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                            + "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")
                    .timeout(15000)
                    .followRedirects(true)
                    .get();

            String fullText = doc.text();

            Elements mailLinks = doc.select("a[href^=mailto:]");
            if (!mailLinks.isEmpty()) {
                sr.email = mailLinks.first().attr("href").replace("mailto:", "").split("\\?")[0].trim();
            } else {
                Matcher m = EMAIL_PATTERN.matcher(fullText);
                if (m.find()) sr.email = m.group();
            }

            Elements telLinks = doc.select("a[href^=tel:]");
            if (!telLinks.isEmpty()) {
                sr.phone = telLinks.first().attr("href").replace("tel:", "").trim();
            } else {
                Matcher m = PHONE_PATTERN.matcher(fullText);
                if (m.find()) sr.phone = m.group();
            }

            Elements addrEls = doc.select("address, [class*=address], [itemprop=address]");
            if (!addrEls.isEmpty()) {
                sr.addressText = addrEls.first().text();
            } else {
                for (String line : fullText.split("\\n")) {
                    if (line.contains("AK ") || line.contains("Alaska")) {
                        sr.addressText = line;
                        break;
                    }
                }
            }

            Elements headings = doc.select("h1,h2,h3,h4");
            for (Element h : headings) {
                String t = h.text().trim();
                if (t.matches("[A-Z][a-z]+ [A-Z][a-z]+")) {
                    sr.contact = t;
                    break;
                }
            }
        } catch (Exception ignored) {
            ignored.printStackTrace();
        }
        return sr;
    }

    // 从 URL 中提取纯域名，例如：
// https://threebearsalaska.com/stores/four-corners-palmer-three-bears
//   -> https://threebearsalaska.com
// http://gunmade.com/stores/alaska/wasilla/...
//   -> http://gunmade.com
    private static String extractDomain(String url) {
        if (url == null || url.isEmpty()) return "";
        try {
            // 保留协议
            String scheme = "https";
            String rest = url;
            int schemeIdx = url.indexOf("://");
            if (schemeIdx >= 0) {
                scheme = url.substring(0, schemeIdx);
                rest = url.substring(schemeIdx + 3);
            }
            // 去掉路径、查询串、锚点
            int end = rest.length();
            for (char c : new char[]{'/', '?', '#'}) {
                int i = rest.indexOf(c);
                if (i >= 0 && i < end) end = i;
            }
            String host = rest.substring(0, end);
            return scheme + "://" + host;
        } catch (Exception e) {
            return url;
        }
    }
}