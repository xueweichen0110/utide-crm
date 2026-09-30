package com.utidebio.util;

import org.jsoup.nodes.Document;
import org.jsoup.nodes.Element;
import org.jsoup.select.Elements;
import java.util.*;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

public class UniversalContactExtractor {

    // 人名简单正则（西语人名：字母+空格+重音字符，简单候选提取，不能保证100%）
    private static final Pattern NAME_PATTERN = Pattern.compile("([A-ZÁÉÍÓÚÑ][a-záéíóúñ]+\\s+[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+.*?)");
    // 邮箱兜底正则（备用）
    private static final Pattern EMAIL_REGEX = Pattern.compile("[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\\.[a-zA-Z]{2,}");
    // 拉美/墨西哥电话正则
    private static final Pattern PHONE_REGEX = Pattern.compile("\\b(\\d{2,3})\\s?(\\d{3,4})\\s?(\\d{4})\\b");

    /**
     * 通用入口方法
     * @param doc 渲染完成的完整页面html
     * @param pageUrl 当前页面地址，存入结果溯源
     * @return 联系人分组列表
     */
    public static List<ContactItem> extract(Document doc, String pageUrl) {
        List<ContactItem> resultList = new ArrayList<>();

        // 1. 找到页面所有 mailto:a标签（锚点）
        Elements mailToLinks = doc.select("a[href^=mailto:]");
        for (Element mailATag : mailToLinks) {
            ContactItem item = new ContactItem();
            item.setSourceUrl(pageUrl);

            // 提取邮箱
            String href = mailATag.attr("href");
            String email = href.replace("mailto:", "").trim();
            if (email.contains("?")) {
                email = email.split("\\?")[0];
            }
            item.setEmail(email);

            // ========== 向上回溯最多3层父节点，作为就近容器 ==========
            Element container = mailATag;
            int upLevel = 0;
            final int MAX_UP_LEVEL = 3;
            while (container.parent() != null && upLevel < MAX_UP_LEVEL) {
                container = container.parent();
                upLevel++;
            }

            // ========== 在这个就近容器内，抓取所有 tel 电话 ==========
            Elements telLinks = container.select("a[href^=tel:]");
            for (Element telTag : telLinks) {
                String telHref = telTag.attr("href").replace("tel:", "").trim();
                if (!telHref.isBlank()) {
                    item.addPhone(telHref);
                }
            }
            // 兜底：容器内文本正则查找电话（无tel标签的文本号码）
            String containerText = container.text();
            Matcher phoneMatcher = PHONE_REGEX.matcher(containerText);
            while (phoneMatcher.find()) {
                String phoneNum = (phoneMatcher.group(1)+" "+phoneMatcher.group(2)+" "+phoneMatcher.group(3)).trim();
                item.addPhone(phoneNum);
            }

            // ========== 在容器文本提取候选联系人姓名 ==========
            String cleanText = containerText.replaceAll("\\s+", " ");
            Matcher nameMatcher = NAME_PATTERN.matcher(cleanText);
            String candidateName = "";
            // 取第一个匹配到的人名
            if (nameMatcher.find()) {
                candidateName = nameMatcher.group(1).trim();
            }
            item.setContactName(candidateName);

            // ========== 计算置信度 ==========
            int conf = 0;
            if (!item.getEmail().isBlank()) conf +=40;
            if (!item.getPhones().isEmpty()) conf +=40;
            if (!candidateName.isBlank()) conf +=20;
            item.setConfidence(conf);

            resultList.add(item);
        }

        // 去重：同一个邮箱多条记录去重
        return deduplicate(resultList);
    }

    /**
     * 简单去重：同一个email只保留一条（置信度高优先）
     */
    private static List<ContactItem> deduplicate(List<ContactItem> rawList) {
        Map<String, ContactItem> map = new HashMap<>();
        for (ContactItem item : rawList) {
            String key = item.getEmail().toLowerCase();
            if (!map.containsKey(key) || map.get(key).getConfidence() < item.getConfidence()) {
                map.put(key, item);
            }
        }
        return new ArrayList<>(map.values());
    }

}
