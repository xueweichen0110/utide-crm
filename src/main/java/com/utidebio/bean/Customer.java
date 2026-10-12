package com.utidebio.bean;

import com.baomidou.mybatisplus.annotation.TableName;
import com.fasterxml.jackson.annotation.JsonInclude;
import com.fasterxml.jackson.databind.node.BooleanNode;

import java.io.Serializable;
import java.util.Date;

//客户数据库映射对象
@TableName(value = "fda_503a_pharmacy", autoResultMap = true)
@JsonInclude(JsonInclude.Include.NON_NULL)
public class Customer implements Serializable {

    private Long id;
    private String customerId;
    private String customerName;
    private String customerType;
    private String country;  //国家
    private String state;    //郡
    private String county;  //县
    private String city;
    private String address;
    private String phone;
    private String email;
    private String source;
    private String sourceUrl;
    private Date syncTime;
    private Boolean enteredAiScreening;
    private String aiLeadRecordId;
    private Boolean syncWechat;
    private Date searchInfoTime;
    private String website;
    private String websiteType;
    private String contact;
    private String businessProfile;
    private String wecomRecordId;

    public Long getId() {
        return id;
    }

    public void setId(Long id) {
        this.id = id;
    }

    public String getCustomerName() {
        return customerName;
    }

    public void setCustomerName(String customerName) {
        this.customerName = customerName;
    }

    public String getCustomerType() {
        return customerType;
    }

    public void setCustomerType(String customerType) {
        this.customerType = customerType;
    }

    public String getSource() {
        return source;
    }

    public void setSource(String source) {
        this.source = source;
    }

    public String getCity() {
        return city;
    }

    public void setCity(String city) {
        this.city = city;
    }

    public String getCustomerId() {
        return customerId;
    }

    public void setCustomerId(String customerId) {
        this.customerId = customerId;
    }

    public String getCountry() {
        return country;
    }

    public void setCountry(String country) {
        this.country = country;
    }

    public String getState() {
        return state;
    }

    public void setState(String state) {
        this.state = state;
    }

    public String getAddress() {
        return address;
    }

    public void setAddress(String address) {
        this.address = address;
    }

    public String getPhone() {
        return phone;
    }

    public void setPhone(String phone) {
        this.phone = phone;
    }

    public String getSourceUrl() {
        return sourceUrl;
    }

    public void setSourceUrl(String sourceUrl) {
        this.sourceUrl = sourceUrl;
    }

    public Date getSyncTime() {
        return syncTime;
    }

    public void setSyncTime(Date syncTime) {
        this.syncTime = syncTime;
    }

    public Boolean getEnteredAiScreening() {
        return enteredAiScreening;
    }

    public void setEnteredAiScreening(Boolean enteredAiScreening) {
        this.enteredAiScreening = enteredAiScreening;
    }

    public String getAiLeadRecordId() {
        return aiLeadRecordId;
    }

    public void setAiLeadRecordId(String aiLeadRecordId) {
        this.aiLeadRecordId = aiLeadRecordId;
    }

    public String getCounty() {
        return county;
    }

    public void setCounty(String county) {
        this.county = county;
    }

    public String getEmail() {
        return email;
    }

    public void setEmail(String email) {
        this.email = email;
    }

    public Boolean getSyncWechat() {
        return syncWechat;
    }

    public void setSyncWechat(Boolean syncWechat) {
        this.syncWechat = syncWechat;
    }

    public Date getSearchInfoTime() {
        return searchInfoTime;
    }

    public void setSearchInfoTime(Date searchInfoTime) {
        this.searchInfoTime = searchInfoTime;
    }

    public String getWebsite() {
        return website;
    }

    public void setWebsite(String website) {
        this.website = website;
    }

    public String getContact() {
        return contact;
    }

    public void setContact(String contact) {
        this.contact = contact;
    }

    public String getWebsiteType() {
        return websiteType;
    }

    public void setWebsiteType(String websiteType) {
        this.websiteType = websiteType;
    }

    public String getBusinessProfile() {
        return businessProfile;
    }

    public void setBusinessProfile(String businessProfile) {
        this.businessProfile = businessProfile;
    }

    public String getWecomRecordId() {
        return wecomRecordId;
    }

    public void setWecomRecordId(String wecomRecordId) {
        this.wecomRecordId = wecomRecordId;
    }
}
