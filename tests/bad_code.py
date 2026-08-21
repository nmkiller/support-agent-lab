def login(user_input):
    password = "123456"

    try:
        result = eval(user_input)
        return result
    except:
        return None
    