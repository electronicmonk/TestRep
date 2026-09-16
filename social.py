import requests


def get_fb_reactions_official(post_id, access_token):
    """
    Fetches the total number of reactions for a specific FB post using Graph API.
    """
    # The endpoint for reactions
    url = f"https://graph.facebook.com/v20.0/{post_id}/reactions"

    # Parameters
    # summary='total_count' tells FB to just return the number, not the list of users
    params = {
        'summary': 'total_count',
        'access_token': access_token
    }

    try:
        response = requests.get(url, params=params)
        data = response.json()

        if 'summary' in data and 'total_count' in data['summary']:
            return data['summary']['total_count']
        else:
            print(f"API Error: {data.get('error', {}).get('message', 'Unknown error')}")
            return None

    except Exception as e:
        print(f"Request failed: {e}")
        return None


# --- Execution ---
if __name__ == "__main__":
    # Example: If the URL is facebook.com/photo.php?fbid=123456789, the ID is 123456789
    MY_POST_ID = "ENTER_POST_ID_HERE"
    MY_TOKEN = "ENTER_YOUR_ACCESS_TOKEN_HERE"

    count = get_fb_reactions_official(MY_POST_ID, MY_TOKEN)

    if count is not None:
        print(f"The post has {count} reactions.")


#how to
# https://developers.facebook.com/docs/graph-api/get-started
# https://developers.facebook.com/tools/explorer/1659236148622329/
# Ollama chat http://127.0.0.1:63345/c/019e44b3-7d89-75bc-8a00-daeca10fc402
