--
-- PostgreSQL database dump
--

\restrict evPqDqoLIqoKw4AhkCZfktAvJLvWIbWyipdnDFXduPbnjqEzCPgx128n5WqJSDS

-- Dumped from database version 16.14 (Homebrew)
-- Dumped by pg_dump version 16.15 (Homebrew)

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: contacts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.contacts (
    id bigint NOT NULL,
    contact_code character varying(50),
    customer_id bigint NOT NULL,
    contact_name character varying(255) NOT NULL,
    "position" character varying(255),
    department character varying(255),
    email character varying(255),
    phone character varying(100),
    notes text,
    wecom_record_id character varying(100),
    sync_status character varying(20) DEFAULT 'pending'::character varying,
    last_synced_at timestamp with time zone,
    sync_error text,
    created_at timestamp with time zone DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamp with time zone DEFAULT CURRENT_TIMESTAMP,
    db_contact_code character varying(50),
    salesperson_userid character varying(100),
    salesperson_name character varying(255),
    CONSTRAINT contacts_sync_status_check CHECK (((sync_status)::text = ANY ((ARRAY['pending'::character varying, 'synced'::character varying, 'failed'::character varying])::text[])))
);


--
-- Name: contacts_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.contacts_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: contacts_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.contacts_id_seq OWNED BY public.contacts.id;


--
-- Name: customers; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.customers (
    id bigint NOT NULL,
    customer_code character varying(50),
    customer_name character varying(255) NOT NULL,
    customer_type character varying(100),
    country_region character varying(100),
    source character varying(100),
    sales_owner_id character varying(100),
    sales_manager_id character varying(100),
    sales_team character varying(100),
    status character varying(50),
    expected_purchase_qty_g numeric(14,3),
    customer_rating character varying(10),
    suggested_rating character varying(10),
    rating_adjustment_reason text,
    rating_basis text,
    manager_confirmation_required boolean DEFAULT false,
    manager_confirmation_status character varying(50),
    purchase_frequency character varying(100),
    first_order_date date,
    next_followup_date date,
    notes text,
    wecom_record_id character varying(100),
    sync_status character varying(20) DEFAULT 'pending'::character varying,
    last_synced_at timestamp with time zone,
    sync_error text,
    created_by character varying(100),
    updated_by character varying(100),
    created_at timestamp with time zone DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamp with time zone DEFAULT CURRENT_TIMESTAMP,
    state character varying(255),
    db_customer_code character varying(50),
    salesperson_userid character varying(100),
    salesperson_name character varying(255)
);


--
-- Name: customers_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.customers_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: customers_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.customers_id_seq OWNED BY public.customers.id;


--
-- Name: lead_signals; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.lead_signals (
    id bigint NOT NULL,
    product_name character varying(255) NOT NULL,
    company_name character varying(500) NOT NULL,
    signal_type character varying(100) NOT NULL,
    signal_source character varying(100) NOT NULL,
    source_record_id character varying(255),
    source_url text,
    evidence text,
    ai_summary text,
    signal_date date,
    confidence numeric(5,4),
    lead_score numeric(5,2),
    country_region character varying(100),
    review_status character varying(50) DEFAULT 'pending'::character varying,
    created_at timestamp with time zone DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamp with time zone DEFAULT CURRENT_TIMESTAMP,
    sponsor_class character varying(100),
    study_status character varying(100),
    product_is_intervention boolean,
    trial_has_us_location boolean,
    intervention_names jsonb,
    priority_level character varying(50),
    wecom_record_id character varying(255),
    sync_status character varying(50) DEFAULT 'pending'::character varying,
    last_synced_at timestamp with time zone,
    sync_error text,
    signal_category character varying(50),
    jurisdiction character varying(50),
    raw_data jsonb
);


--
-- Name: lead_signals_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.lead_signals_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: lead_signals_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.lead_signals_id_seq OWNED BY public.lead_signals.id;


--
-- Name: opportunities; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.opportunities (
    id bigint NOT NULL,
    db_opportunity_code character varying(50),
    customer_id bigint NOT NULL,
    contact_id bigint,
    product_name character varying(255),
    stage character varying(100),
    expected_quantity_g numeric(14,3),
    purchase_frequency character varying(100),
    decision_maker character varying(255),
    customer_need text,
    core_concern text,
    next_action text,
    expected_close_cycle character varying(100),
    status character varying(50) DEFAULT 'open'::character varying,
    wecom_record_id character varying(100),
    sync_status character varying(20) DEFAULT 'pending'::character varying,
    last_synced_at timestamp with time zone,
    sync_error text,
    created_at timestamp with time zone DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamp with time zone DEFAULT CURRENT_TIMESTAMP,
    salesperson_userid character varying(100),
    salesperson_name character varying(255),
    CONSTRAINT opportunities_sync_status_check CHECK (((sync_status)::text = ANY ((ARRAY['pending'::character varying, 'synced'::character varying, 'failed'::character varying])::text[])))
);


--
-- Name: opportunities_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.opportunities_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: opportunities_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.opportunities_id_seq OWNED BY public.opportunities.id;


--
-- Name: sales_activities; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.sales_activities (
    id bigint NOT NULL,
    db_activity_code character varying(50),
    customer_id bigint NOT NULL,
    contact_id bigint,
    opportunity_id bigint,
    activity_type character varying(100),
    channel character varying(100),
    activity_date timestamp with time zone DEFAULT CURRENT_TIMESTAMP,
    raw_text text NOT NULL,
    ai_summary text,
    product_name character varying(255),
    demand_quantity_g numeric(14,3),
    customer_request text,
    main_obstacle text,
    next_action text,
    next_followup_date date,
    salesperson character varying(100),
    is_effective boolean,
    wecom_record_id character varying(100),
    sync_status character varying(20) DEFAULT 'pending'::character varying,
    last_synced_at timestamp with time zone,
    sync_error text,
    created_at timestamp with time zone DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamp with time zone DEFAULT CURRENT_TIMESTAMP,
    salesperson_userid character varying(100),
    salesperson_name character varying(255),
    CONSTRAINT sales_activities_sync_status_check CHECK (((sync_status)::text = ANY ((ARRAY['pending'::character varying, 'synced'::character varying, 'failed'::character varying])::text[])))
);


--
-- Name: sales_activities_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.sales_activities_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: sales_activities_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.sales_activities_id_seq OWNED BY public.sales_activities.id;


--
-- Name: contacts id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contacts ALTER COLUMN id SET DEFAULT nextval('public.contacts_id_seq'::regclass);


--
-- Name: customers id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.customers ALTER COLUMN id SET DEFAULT nextval('public.customers_id_seq'::regclass);


--
-- Name: lead_signals id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.lead_signals ALTER COLUMN id SET DEFAULT nextval('public.lead_signals_id_seq'::regclass);


--
-- Name: opportunities id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.opportunities ALTER COLUMN id SET DEFAULT nextval('public.opportunities_id_seq'::regclass);


--
-- Name: sales_activities id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sales_activities ALTER COLUMN id SET DEFAULT nextval('public.sales_activities_id_seq'::regclass);


--
-- Name: contacts contacts_contact_code_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contacts
    ADD CONSTRAINT contacts_contact_code_key UNIQUE (contact_code);


--
-- Name: contacts contacts_db_contact_code_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contacts
    ADD CONSTRAINT contacts_db_contact_code_key UNIQUE (db_contact_code);


--
-- Name: contacts contacts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contacts
    ADD CONSTRAINT contacts_pkey PRIMARY KEY (id);


--
-- Name: customers customers_customer_code_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.customers
    ADD CONSTRAINT customers_customer_code_key UNIQUE (customer_code);


--
-- Name: customers customers_db_customer_code_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.customers
    ADD CONSTRAINT customers_db_customer_code_key UNIQUE (db_customer_code);


--
-- Name: customers customers_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.customers
    ADD CONSTRAINT customers_pkey PRIMARY KEY (id);


--
-- Name: lead_signals lead_signals_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.lead_signals
    ADD CONSTRAINT lead_signals_pkey PRIMARY KEY (id);


--
-- Name: lead_signals lead_signals_product_name_company_name_signal_source_source_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.lead_signals
    ADD CONSTRAINT lead_signals_product_name_company_name_signal_source_source_key UNIQUE (product_name, company_name, signal_source, source_record_id);


--
-- Name: opportunities opportunities_db_opportunity_code_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.opportunities
    ADD CONSTRAINT opportunities_db_opportunity_code_key UNIQUE (db_opportunity_code);


--
-- Name: opportunities opportunities_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.opportunities
    ADD CONSTRAINT opportunities_pkey PRIMARY KEY (id);


--
-- Name: sales_activities sales_activities_db_activity_code_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sales_activities
    ADD CONSTRAINT sales_activities_db_activity_code_key UNIQUE (db_activity_code);


--
-- Name: sales_activities sales_activities_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sales_activities
    ADD CONSTRAINT sales_activities_pkey PRIMARY KEY (id);


--
-- Name: idx_contacts_customer_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_contacts_customer_id ON public.contacts USING btree (customer_id);


--
-- Name: idx_contacts_sync_status; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_contacts_sync_status ON public.contacts USING btree (sync_status);


--
-- Name: idx_customers_wecom_record_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_customers_wecom_record_id ON public.customers USING btree (wecom_record_id);


--
-- Name: idx_opportunities_contact_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_opportunities_contact_id ON public.opportunities USING btree (contact_id);


--
-- Name: idx_opportunities_customer_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_opportunities_customer_id ON public.opportunities USING btree (customer_id);


--
-- Name: idx_opportunities_sync_status; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_opportunities_sync_status ON public.opportunities USING btree (sync_status);


--
-- Name: idx_sales_activities_contact_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_sales_activities_contact_id ON public.sales_activities USING btree (contact_id);


--
-- Name: idx_sales_activities_customer_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_sales_activities_customer_id ON public.sales_activities USING btree (customer_id);


--
-- Name: idx_sales_activities_opportunity_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_sales_activities_opportunity_id ON public.sales_activities USING btree (opportunity_id);


--
-- Name: contacts contacts_customer_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contacts
    ADD CONSTRAINT contacts_customer_id_fkey FOREIGN KEY (customer_id) REFERENCES public.customers(id) ON UPDATE CASCADE ON DELETE RESTRICT;


--
-- Name: opportunities opportunities_contact_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.opportunities
    ADD CONSTRAINT opportunities_contact_id_fkey FOREIGN KEY (contact_id) REFERENCES public.contacts(id) ON DELETE SET NULL;


--
-- Name: opportunities opportunities_customer_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.opportunities
    ADD CONSTRAINT opportunities_customer_id_fkey FOREIGN KEY (customer_id) REFERENCES public.customers(id) ON DELETE RESTRICT;


--
-- Name: sales_activities sales_activities_contact_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sales_activities
    ADD CONSTRAINT sales_activities_contact_id_fkey FOREIGN KEY (contact_id) REFERENCES public.contacts(id) ON DELETE SET NULL;


--
-- Name: sales_activities sales_activities_customer_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sales_activities
    ADD CONSTRAINT sales_activities_customer_id_fkey FOREIGN KEY (customer_id) REFERENCES public.customers(id) ON DELETE RESTRICT;


--
-- Name: sales_activities sales_activities_opportunity_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sales_activities
    ADD CONSTRAINT sales_activities_opportunity_id_fkey FOREIGN KEY (opportunity_id) REFERENCES public.opportunities(id) ON DELETE SET NULL;


--
-- PostgreSQL database dump complete
--

\unrestrict evPqDqoLIqoKw4AhkCZfktAvJLvWIbWyipdnDFXduPbnjqEzCPgx128n5WqJSDS

