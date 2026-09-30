package com.utidebio.util;

import org.jsoup.Jsoup;
import org.jsoup.nodes.Document;
import org.jsoup.nodes.Element;
import org.jsoup.select.Elements;
import org.openqa.selenium.chrome.ChromeDriver;
import org.openqa.selenium.chrome.ChromeOptions;

import java.io.IOException;
import java.util.*;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

public class HtmlContactExtractor {

    // 邮箱正则
    private static final Pattern EMAIL_PATTERN = Pattern.compile("[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\\.[a-zA-Z]{2,}");
    // 国内手机号 / 座机
    private static final Pattern PHONE_PATTERN = Pattern.compile("1[3-9]\\d{9}|0\\d{2,3}-\\d{7,8}");

    /**
     * 请求网页，获取HTML文档
     */
    public static Document getHtmlDoc(String url) throws IOException {
        return Jsoup.connect(url)
                .userAgent("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")
                .header("Accept", "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8")
                .header("Accept-Language", "zh-CN,zh;q=0.9")
                .timeout(15000) // 拉长超时
                .maxBodySize(0) // 不限制html大小
                .get();
    }

    public static Document getSeleniumRenderHtml(String url) throws  IOException {
        ChromeOptions options = new ChromeOptions();
        options.addArguments("--headless=new");
        ChromeDriver driver = new ChromeDriver(options);
        driver.get(url);
        String renderedHtml = driver.getPageSource();
        // renderedHtml 传入上面的 extractEmails / extractPhones
        System.out.println(renderedHtml);
        driver.quit();
        return Document.createShell(renderedHtml);
    }

    /**
     * 正则提取邮箱，自动去重
     */
    public static Set<String> extractEmails(String htmlText) {
        Set<String> emailSet = new HashSet<>();
        Matcher matcher = EMAIL_PATTERN.matcher(htmlText);
        while (matcher.find()) {
            emailSet.add(matcher.group());
        }
        return emailSet;
    }

    /**
     * 正则提取电话，自动去重
     */
    public static Set<String> extractPhones(String htmlText) {
        Set<String> phoneSet = new HashSet<>();
        Matcher matcher = PHONE_PATTERN.matcher(htmlText);
        while (matcher.find()) {
            phoneSet.add(matcher.group());
        }
        return phoneSet;
    }

    /**
     * DOM选择器提取联系人（示例，需要根据目标网站调整选择器）
     * 通用提取效果有限，网站结构各不相同
     */
    public static Set<String> extractContactName(Document doc) {
        Set<String> nameSet = new HashSet<>();
        // 匹配包含联系人相关的标签，按需修改css选择器
        Elements eles = doc.select("p,div,span:contains(联系人),:contains(姓名),:contains(负责人)");
        for (Element ele : eles) {
            String text = ele.text().trim();
            if (!text.isEmpty()) {
                nameSet.add(text);
            }
        }
        return nameSet;
    }

    public static void main(String[] args) throws IOException {

        //mapquest
        String targetUrl = "https://www.starmedica.com/";
        // html = Selenium/Playwright拿到的渲染后pageSource
        Document doc = getSeleniumRenderHtml(targetUrl);
//        String url = "https://www.starmedica.com/home/es/convenios";
        List<ContactItem> list = UniversalContactExtractor.extract(doc, targetUrl);
        for (ContactItem c : list) {
            System.out.println(c);
        }
    }
}

