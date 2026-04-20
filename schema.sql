
CREATE TABLE users(id INTEGER PRIMARY KEY,name TEXT,role TEXT,username TEXT,password TEXT);
CREATE TABLE classes(id INTEGER PRIMARY KEY,class_name TEXT);
CREATE TABLE subjects(id INTEGER PRIMARY KEY,class_id INTEGER,subject_name TEXT);
CREATE TABLE chapters(id INTEGER PRIMARY KEY,subject_id INTEGER,chapter_name TEXT);
CREATE TABLE materials(id INTEGER PRIMARY KEY,chapter_id INTEGER,type TEXT,file_path TEXT);
CREATE TABLE chatbot_docs(id INTEGER PRIMARY KEY,chapter_id INTEGER,content TEXT,language TEXT);
CREATE TABLE progress(id INTEGER PRIMARY KEY,user_id INTEGER,chapter_id INTEGER,completed INTEGER);
