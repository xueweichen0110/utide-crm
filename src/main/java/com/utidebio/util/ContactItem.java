package com.utidebio.util;

import java.util.ArrayList;
import java.util.List;

/**
 * 联系人实体
 */
public class ContactItem {
    // 候选联系人姓名
    private String contactName;
    private String email;
    private List<String> phones = new ArrayList<>();
    // 来源页面url，方便追溯
    private String sourceUrl;
    // 置信度 0~100
    private int confidence;

    public String getContactName() {
        return contactName;
    }

    public void setContactName(String contactName) {
        this.contactName = contactName;
    }

    public String getEmail() {
        return email;
    }

    public void setEmail(String email) {
        this.email = email;
    }

    public List<String> getPhones() {
        return phones;
    }

    public void addPhone(String phone) {
        if (!phones.contains(phone)) {
            phones.add(phone);
        }
    }

    public String getSourceUrl() {
        return sourceUrl;
    }

    public void setSourceUrl(String sourceUrl) {
        this.sourceUrl = sourceUrl;
    }

    public int getConfidence() {
        return confidence;
    }

    public void setConfidence(int confidence) {
        this.confidence = confidence;
    }

    @Override
    public String toString() {
        return "ContactItem{" +
                "contactName='" + contactName + '\'' +
                ", email='" + email + '\'' +
                ", phones=" + phones +
                ", confidence=" + confidence +
                '}';
    }
}
